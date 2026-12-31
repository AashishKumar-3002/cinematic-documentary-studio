# Dependency environments

Use separate environments where the engines require incompatible packages.

| Manifest | Purpose |
| --- | --- |
| backend.txt | Minimal backend API, MCP and persistent state |
| production.txt | Backend plus CPU-side production, vision and procedural adapters |
| test.txt | Backend plus offline legacy regression dependencies; no neural runtime or model downloads |
| core.txt | Existing native film runtime |
| core.lock.txt | Original captured workstation environment (reference only) |
| audio.txt / audio.lock.txt | Optional isolated audio analysis |
| research.txt / research.lock.txt | Optional research/runtime environment |

Run `python -m pip install -r requirements/backend.txt` for backend-only use.
Use `requirements/test.txt` to run the complete project test suite. FFmpeg and
FFprobe are external prerequisites for real media tests. Neural runtime setup
remains controlled by `python video.py setup`; no dependency is installed or
model downloaded just by running the backend or importing a test.

The root `requirements.txt` and `studio_backend/requirements.txt` forward to
their canonical manifests for backward compatibility. No original engine or
workstation pins were changed.
