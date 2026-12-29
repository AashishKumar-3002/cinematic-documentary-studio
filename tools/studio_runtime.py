"""Locate native tools on Windows, macOS and Linux without installing system packages."""
from functools import lru_cache
import subprocess
import os
import platform
import shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def find_tool(name,required=True):
    if name not in {'ffmpeg','ffprobe'}:raise ValueError(f'Unsupported runtime tool: {name}')
    windows=platform.system()=='Windows'
    local=ROOT/'tools/bin'/(name+'.exe' if windows else name)
    if local.is_file() and (windows or os.access(local,os.X_OK)):return str(local)
    found=shutil.which(name)
    if found:return found
    if required:
        raise FileNotFoundError(f'{name} is missing. Put a compatible executable under tools/bin or on PATH; see docs/SETUP.md.')
    return None


@lru_cache(maxsize=8)
def frame_passthrough(executable):
    """Keep input frames and timing. Prefer the per-stream option when available."""
    info = subprocess.run([executable, "-hide_banner", "-h", "full"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)
    if info.returncode == 0 and b"-fps_mode" not in info.stdout and b"-vsync " in info.stdout:
        return ("-vsync", "0")
    return ("-fps_mode", "passthrough")
