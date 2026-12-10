#!/usr/bin/env zsh
set -eu
monitor_dir="${0:A:h}"
exec bash "$monitor_dir/monitor.sh" "$@"
