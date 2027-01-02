"""Launch a trusted provider with offline library settings and block Python TCP downloads.

This is a guard against incidental downloads, not a sandbox for untrusted code.
"""
import os
from pathlib import Path
import runpy
import sys


def guard(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        raise PermissionError("Offline audio provider requires locally staged weights")


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    sys.addaudithook(guard)
    sys.argv = sys.argv[1:]
    sys.path.insert(0, str(Path(sys.argv[0]).resolve().parent))
    runpy.run_path(sys.argv[0], run_name="__main__")
