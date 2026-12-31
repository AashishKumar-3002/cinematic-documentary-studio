# Repository structure

Backend-first organization. The frontend is preserved but deliberately frozen.
No browser server or frontend build is required to develop or test the backend.

| Location | Responsibility |
| --- | --- |
| studio_backend/ | Shared project, asset and take graph; typed service, API, MCP, worker and adapters |
| tools/runtime/ | Private runtime orchestration; local video setup, provisioning and dispatch |
| tools/ | Existing engine implementations and CLI integrations; migrate by domain through the shared API as parity is verified |
| generation/ | Device-aware model catalog, style/data definitions and production examples |
| hub/ and workflows/ | Capability catalog, stage handoffs, agent entry point and production guidance |
| .agents/skills/ | Original canonical skills and vendored source resources. Do not reorganize upstream paths. |
| tests/ | All first-party unit/regression/integration tests, grouped by domain |
| tests/fixtures/ and tests/smoke/ | Shared synthetic data and explicit inference smoke tests |
| requirements/ | Canonical separated dependency manifests |
| docs/ | Architecture, runtime guides, production references, and retained product/design documentation |
| projects/ and templates/ | Project assets, source, templates and legacy production manifests |
| editor/ and hub/dashboard/ | Existing UI; not integrated or redesigned in this backend work |

## Root policy

Only `studio.py`, `video.py` and the tiny legacy `ltx_ready.py` compatibility
launcher are Python entry points at the root. New implementation code goes into
its owning package, and new tests go into `tests/`. The regular
`requirements.txt`, Node package manifests, README, contribution/licence notices,
and agent guidance stay at root for conventional tooling.

We moved all 20 root test modules and 25 existing tools test modules without
removing their assertions. The smoke runner is now explicit; common media/model
fixtures are no longer imported from unrelated test modules. The root video
runtime implementation is now in `tools/runtime/ltx_ready.py`, with its existing
cache root, private virtual environments and CLI arguments preserved. The
legacy `ltx_ready` import resolves to the same module object as the implementation.

The original dependency sets are under `requirements/` with the same pins.
The source and backend CI jobs use the unified test tree. Instructions, module
references, setup launchers, and Markdown links changed with the layout.

## Migration boundaries

This cleanup changes organization and validation rather than replacing engines,
models or production formats. The legacy flat engine modules still exist under
`tools/` because old scripts, skill references and model workers import them.
The backend now routes core production through typed adapters and a durable run controller. Keep the legacy modules stable until domain migrations have equivalence tests; do not use path aliases or delete functionality merely to flatten the tree.
No existing model cache, project data or local runtime environment needs moving.

Backend-only validation: [test guide](../tests/README.md).
