#!/usr/bin/env bash
set -euo pipefail
exec uv run --no-project --script "$(dirname "${BASH_SOURCE[0]}")/tasks.py" "$@"
