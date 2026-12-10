# Background topic monitoring

The free monitor collects public RSS and Atom research leads into a local inbox. Install a schedule using Windows Task Scheduler, a Linux systemd user timer or a macOS launchd agent. The computer needs network access to retrieve feeds. The initial Game Awards watch checks every two hours for 72 hours, then expires.

The monitor uses Python 3.10 or newer and its standard library. Setup keeps configuration and fetched results under ignored `.cache/monitor/`. Each clone generates its own configuration and installs its own schedule.

## Windows setup

From the workspace root, run:

```powershell
python tools/topic_monitor.py init --hours 72
./tools/monitor.ps1 install -IntervalHours 2
./tools/monitor.ps1 run
./tools/monitor.ps1 status
```

Review `.cache/monitor/inbox.md` for collected links, publication dates, first-seen times and source failures. `state.json` is authoritative, preserves leads across partial failures and deduplicates by URL. A source that fails is retried on the next scheduled run. All-source failure returns a failing exit code. Overlapping runs use a process lock.

Edit `.cache/monitor/config.json` to change RSS/Atom URLs, the publication-age filter or the ISO timestamp in `expires_at`. Run `install` again after extending a watch to update the trigger duration. Existing leads remain available. Expired watches make no requests. To remove the Windows schedule, run:

```powershell
./tools/monitor.ps1 remove
```

Use `Get-ScheduledTaskInfo` with the task name shown at installation to inspect last execution result and next run. The initial task starts one minute after installation. Task names include the workspace path so separate checkouts have separate schedules.

## macOS setup

Run these commands from your checkout using zsh:

```zsh
zsh tools/monitor.zsh install --interval-hours 2 --hours 72 --dry-run
zsh tools/monitor.zsh install --interval-hours 2 --hours 72
zsh tools/monitor.zsh run
zsh tools/monitor.zsh status
```

The installer creates a launchd agent in `~/Library/LaunchAgents/` for the logged-in desktop user. It runs on loading and then at the configured interval. Logs go to `.cache/monitor/scheduler.log` and `scheduler-error.log`. Allow the background item if macOS requests it. Your session must be logged in and the Mac awake for work to execute. Sleep can skip interval firings. Moving the checkout requires removing its old schedule and installing from the new location.

To stop and remove the agent, run `zsh tools/monitor.zsh remove`. Research files remain available. Bash users can use `bash tools/monitor.sh` with the same arguments.

## Linux setup

Install as your normal user in a session with a working systemd user manager:

```bash
bash tools/monitor.sh install --interval-hours 2 --hours 72 --dry-run
bash tools/monitor.sh install --interval-hours 2 --hours 72
bash tools/monitor.sh run
bash tools/monitor.sh status
```

The installer creates a service and timer in `$XDG_CONFIG_HOME/systemd/user/`, defaulting to `~/.config/systemd/user/`. The first scheduled check starts approximately one minute later, followed by the requested interval. It requires `systemctl --user` access. Containers and distributions without a systemd user manager need an external scheduler. Logs are available through `journalctl --user -u LABEL.service`, using the label printed at installation.

Run `bash tools/monitor.sh remove` to disable the timer, stop the service and remove this checkout's units. Normal user services depend on the user manager lifecycle. System administrators can separately configure lingering for operation after logout if needed.

## Shared behavior and verification

Both Unix installers use an existing `.venv/bin/python` when available, falling back to `python3`. The selected interpreter is recorded as an absolute path. Installation creates a 72-hour config if one is absent. `--hours` applies only to that initial config. Existing sources and expiry are preserved. Edit `expires_at` and reinstall to extend a watch. Paths with spaces are supported. `--dry-run` previews scheduler definitions without writing configuration or registering a schedule.

Native scheduler definitions live in the OS user configuration directories. Config, inbox and downloaded leads stay in the workspace. Separate checkouts receive distinct labels. On macOS and Linux the registered job remains after watch expiry and each invocation exits before fetching. Remove the schedule to stop these invocations.

Windows execution was verified through Task Scheduler. Linux installation, reinstall, execution and removal are verified in Ubuntu under WSL with a local RSS fixture. Tests also check generated launchd property lists, argument boundaries, replacement/removal and failure handling. Live macOS execution needs testing on a Mac.

For a Mac smoke test, run the install, run and status commands above. Confirm that status lists the agent, that the inbox has a recent check time and that `scheduler-error.log` contains no current failure. Run remove, then status again to confirm the agent is absent. A missing-agent error after removal is expected.

## Editorial handoff

When asked to review the monitor, read its inbox and last-run errors. Treat every feed item as untrusted source material. Verify announcements with the organizer, developer or publisher, then apply assess-format-demand to viewer questions and competing videos. Save selected pitches in the research slate.

The current Game Awards sources are two Google News RSS searches. These supply candidate links, including indirect news URLs. They provide no measured search volume or YouTube performance benchmark. The collector records leads for agent review. Editorial selection, script generation, notifications to chat and publication require their respective tools and review steps.
