#!/usr/bin/env bash
set -euo pipefail
monitor_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
monitor_root="$(cd -- "$monitor_dir/.." && pwd)"
monitor_python="$monitor_root/.venv/bin/python"
if [[ ! -x "$monitor_python" ]]; then
    monitor_python="$(command -v python3)"
fi
exec "$monitor_python" "$monitor_dir/monitor_schedule.py" "$@"
