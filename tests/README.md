# Studio tests

All first-party Python tests live here. Run commands from the repository root.

## Backend only (no frontend, no neural inference)

```sh
python -m pip install -r requirements/production.txt
python -m studio_backend.demo
python -m unittest discover -s tests/backend -t . -v
```

The demo, native film/episode fixtures and real media tests require FFmpeg/FFprobe. Use `python -m studio_backend.benchmark --out output/backend-baseline` for a persistent media and audit artifact. They use temporary synthetic
media, not a professional-quality generation benchmark.

## Full offline regression suite

```sh
python -m pip install -r requirements/test.txt
python -m unittest discover -s tests -t . -v
```

| Directory | Coverage |
| --- | --- |
| backend/ | API, project/take graph, jobs and worker |
| production/ | Story planning, episode and scene assembly, hybrid, cinema, cut room |
| engines/ | Hardware routes, model catalog, provisioning, pinning, local inference contracts |
| quality/ | Temporal motion, fidelity, visual checks and selection |
| performance/ | Characters, rigging, pose and motion |
| audio/ | Voice, dialogue, audio sync and mixing |
| infrastructure/ | Hub, registry structure, setup and runtime |
| discovery/ | Research, scheduling and publishing contracts (mocked, no external actions) |
| fixtures/ | Shared synthetic media, paths and fake model bundles |
| smoke/ | Explicit opt-in neural smoke checks, not discovered automatically |

You can run a single suite with `python -m unittest discover -s tests/engines -t . -v`
or module with `python -m unittest tests.production.test_episode -v`.
Native neural tests remain opt-in using their existing environment variables
and the provisioned runtime. The LTX setup smoke check explicitly runs
`python -m tests.smoke.ltx_compact` in the private LTX environment. No frontend
server or JavaScript build is required by these commands.

CI discovers the consolidated suite; first-party regression tests must not
be added to root or `tools/tests/`. Third-party skills retain their upstream
test locations and licences.
