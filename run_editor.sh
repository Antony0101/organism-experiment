#!/usr/bin/env bash
# Launch the Qt desktop editor; relative project/scene paths use the repo root.
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python_bin="$project_dir/.venv/bin/python"

if [[ ! -x "$python_bin" ]]; then
    printf '%s\n' \
        "Missing project Python environment: $python_bin" \
        'Create it with: python3 -m venv .venv' \
        "Then install Qt support: .venv/bin/python -m pip install -e '.[desktop]'" >&2
    exit 1
fi

# WSLg's socket can be outside XDG_RUNTIME_DIR. Keep explicit Qt platform choices.
if [[ -z "${QT_QPA_PLATFORM:-}" && -S /mnt/wslg/runtime-dir/wayland-0 ]]; then
    export QT_QPA_PLATFORM=wayland
    export WAYLAND_DISPLAY=/mnt/wslg/runtime-dir/wayland-0
fi

cd -- "$project_dir"
exec "$python_bin" -m simworld.editor.desktop "$@"
