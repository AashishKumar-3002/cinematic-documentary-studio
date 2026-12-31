"""Compatibility launcher for the local video runtime; use video.py for new commands."""
import sys
from tools.runtime import ltx_ready as _runtime

if __name__ == "__main__":
    raise SystemExit(_runtime.main())

# Both import paths refer to the same module, including patched configuration.
sys.modules[__name__] = _runtime
