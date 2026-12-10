"""Install a per-user launchd agent on macOS or systemd timer on Linux."""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys

import topic_monitor


def systemd_quote(value):
    """Quote a systemd directive value, including literal specifiers and dollars."""
    value = str(value)
    if "\n" in value or "\r" in value:
        raise ValueError("Scheduler paths must fit on one line")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def jobs(system, root, python, home, interval):
    key = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    label = "com.cinematicstudio.monitor." + key
    script = root / "tools/topic_monitor.py"
    command = [str(python), str(script), "run"]
    if system == "Darwin":
        content = plistlib.dumps({
            "Label": label, "ProgramArguments": command,
            "WorkingDirectory": str(root), "RunAtLoad": True,
            "StartInterval": interval * 3600,
            "StandardOutPath": str(root / ".cache/monitor/scheduler.log"),
            "StandardErrorPath": str(root / ".cache/monitor/scheduler-error.log"),
        }).decode("utf-8")
        return label, {home / "Library/LaunchAgents" / (label + ".plist"): content}
    if system != "Linux":
        raise ValueError("Use tools/monitor.ps1 for Windows scheduling")
    directory = Path(os.environ.get("XDG_CONFIG_HOME", str(home / ".config"))) / "systemd/user"
    # systemd normally expands dollar expressions in ExecStart. ':' disables this.
    execution = ":" + " ".join(systemd_quote(arg) for arg in command)
    service = ("[Unit]\nDescription=Content studio feed monitor\n\n"
               "[Service]\nType=oneshot\nWorkingDirectory=" + str(root).replace("%", "%%")
               + "\nExecStart=" + execution + "\nTimeoutStartSec=600\n")
    timer = ("[Unit]\nDescription=Content studio feed watch\n\n"
             "[Timer]\nOnActiveSec=60s\nOnUnitActiveSec=" + str(interval)
             + "h\nAccuracySec=30s\n\n[Install]\nWantedBy=timers.target\n")
    return label, {directory / (label + ".service"): service,
                   directory / (label + ".timer"): timer}


def execute(command, quiet=False):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("Command failed: " + " ".join(command) + "\n"
                           + result.stderr.strip() + "\n"
                           + "Check the user scheduler/session and retry. Use status to inspect the result.")
    if result.stdout.strip() and not quiet:
        print(result.stdout.strip())
    return result


def configure(system, command, label, files):
    if system == "Linux":
        if not shutil.which("systemctl"):
            raise RuntimeError("Linux scheduling requires systemctl and a running systemd user manager")
        execute(["systemctl", "--user", "show-environment"], quiet=True)
        timer = label + ".timer"
        if command == "status":
            execute(["systemctl", "--user", "show", timer, label + ".service",
                     "--property=LoadState,ActiveState,NextElapseUSecMonotonic,Result,ExecMainStatus"])
        elif command == "install":
            for path, content in files.items():
                topic_monitor.atomic_write(path, content)
            execute(["systemctl", "--user", "daemon-reload"])
            execute(["systemctl", "--user", "enable", timer])
            execute(["systemctl", "--user", "restart", timer])
        else:
            # Preserve results. Removal touches only this checkout's named units.
            execute(["systemctl", "--user", "disable", "--now", timer])
            execute(["systemctl", "--user", "stop", label + ".service"])
            for path in files:
                path.unlink(missing_ok=True)
            execute(["systemctl", "--user", "daemon-reload"])
        return
    if not shutil.which("launchctl"):
        raise RuntimeError("macOS scheduling requires launchctl in a logged-in desktop session")
    domain = "gui/" + str(os.getuid())
    target = domain + "/" + label
    path = next(iter(files))
    if command == "status":
        execute(["launchctl", "print", target])
        return
    loaded = subprocess.run(["launchctl", "print", target], capture_output=True, text=True)
    if loaded.returncode == 0:
        execute(["launchctl", "bootout", target])
    elif "Could not find service" not in loaded.stderr and "Could not find service" not in loaded.stdout:
        raise RuntimeError("Cannot inspect launchd agent: " + loaded.stderr.strip())
    if command == "install":
        topic_monitor.atomic_write(path, files[path])
        execute(["launchctl", "bootstrap", domain, str(path)])
    else:
        path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "run", "status", "remove"])
    parser.add_argument("--interval-hours", type=int, choices=range(1, 25), default=2)
    parser.add_argument("--hours", type=int, default=72,
                        help="Initial watch duration, used only when creating config")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.hours <= 0:
        parser.error("--hours must be positive")
    root = topic_monitor.ROOT
    config_path = topic_monitor.DEFAULT_CONFIG
    if args.command == "run":
        if args.dry_run:
            print("Would run " + str(root / "tools/topic_monitor.py"))
            return 0
        return topic_monitor.run(config_path)
    label, files = jobs(platform.system(), root, Path(sys.executable).absolute(),
                        Path.home(), args.interval_hours)
    if args.dry_run:
        print(json.dumps({"action": args.command, "label": label,
                          "config": str(config_path),
                          "files": {str(p): c for p, c in files.items()}}, indent=2))
        return 0
    if args.command == "install":
        if not config_path.exists():
            config = json.loads((root / "tools/monitor-sources.example.json").read_text(encoding="utf-8"))
            config["expires_at"] = (topic_monitor.now() + timedelta(hours=args.hours)).isoformat()
            topic_monitor.atomic_write(config_path, json.dumps(config, indent=2) + "\n")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if datetime.fromisoformat(config["expires_at"]) <= topic_monitor.now():
            raise ValueError("Watch expired. Extend expires_at in .cache/monitor/config.json and reinstall.")
    configure(platform.system(), args.command, label, files)
    print(args.command + " completed for " + label)
    if args.command == "install":
        print("Inbox: " + str(config_path.parent / "inbox.md"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
