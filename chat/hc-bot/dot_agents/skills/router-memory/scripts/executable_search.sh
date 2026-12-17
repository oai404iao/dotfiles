#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)
exec uv run --no-project --script "$root/scripts/memory_search.py" "$@"
