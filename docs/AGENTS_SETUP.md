# Use your preferred agent

Clone this repository and keep the checkout available. Use Python 3.11+ for the dependency-free hub CLI. Skill discovery and video-runtime installation are separate steps.

```sh
python studio.py list
python studio.py install --agent claude --pack core --dry-run
python studio.py install --agent claude --pack core
```

| Agent option | Default project destination | Installation |
| --- | --- | --- |
| `codex` | `.agents/skills/` | Canonical skills are already present; reports native discovery, no copies |
| `claude` | `.claude/skills/` | Local bridge skills |
| `cursor` | `.cursor/skills/` | Local bridge skills; verify this location in your agent version |
| `copilot` | `.github/skills/` | Local bridge skills |
| `generic` | `.agent-skills/` | Explicit loaders for an agent that can read local Markdown |

For another host, specify its exact skills directory:

```sh
python studio.py install --target /path/to/my-project/agent-skills --pack research --dry-run
python studio.py install --target /path/to/my-project/agent-skills --pack research
```

The custom target is opt-in and may be outside this checkout. It receives only bridge instructions and ownership markers, never runtimes, credentials or model data. The root studio workspace stays here. You can add packs over time; `--pack all` exposes every skill. Small packs reduce irrelevant choices in agents that honour those directories. Codex reads the canonical repository skills, so this CLI does not hide nonselected canonical skills from it.

## How the bridges work

Each installed SKILL.md retains the original frontmatter and points to the full canonical skill with an absolute local path. It tells the agent where to resolve references and run commands. This avoids broken relative paths, copying vendor libraries and needing symlink privileges on Windows. Bridges require filesystem access to this checkout; they are not self-contained uploads for hosted chat agents.

Installation preflights all selected destinations and refuses unmanaged skill folders or locally edited bridges. Re-running updates only unchanged bridges owned by this checkout. It never deletes existing skills or changes account settings. To remove a bridge, remove its individual generated folder after checking `.studio-bridge.json`. Do not delete the canonical source folders. If the checkout moves, reinstall from the new location into an empty target or deliberately remove the old owned bridges first. Local absolute paths and generated adapters are ignored by Git.

Restart or reload your host if new skills are not discovered. Test by asking it to use `content-studio` and report the workspace and next step for a new project. The installer verifies files, not live host behaviour; no Claude/Cursor/Copilot session activation is claimed. Hosts without local filesystem and command access need a separate packaged integration.

## Runtime setup

Start with [SETUP.md](SETUP.md) for native narration/rendering. Add only the capabilities selected in [CAPABILITIES.md](CAPABILITIES.md). The hub installer downloads nothing. New users should edit the copied project profile rather than inheriting the original owner's channel/voice choices blindly.

Directory references checked against [Claude Code](https://code.claude.com/docs/en/skills), [Copilot](https://docs.github.com/en/copilot/concepts/customizations/agent-skills), and the [Agent Skills standard](https://agentskills.io/specification), 11 December 2026. Host conventions can change; `--target` is the explicit fallback. Generic skill-manager installation of a single vendored skill does not install this studio's external tools or project resources.
