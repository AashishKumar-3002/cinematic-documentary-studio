#!/usr/bin/env python3
"""Stable entry point for the content studio and the new production backend."""
import sys


def main():
    if sys.argv[1:2] == ["backend"]:
        from studio_backend.__main__ import main as backend
        return backend(sys.argv[2:])
    from tools.studio_hub import main as hub
    return hub()


if __name__ == "__main__":
    raise SystemExit(main())
