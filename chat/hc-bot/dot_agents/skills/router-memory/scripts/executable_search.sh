#!/usr/bin/env bash
# 检索 hc-bot 记忆：长期记忆（memory/ 主题文件）与短期记忆（memory/active-tasks/）。
# 先精确匹配 frontmatter keywords 的每一项（忽略大小写），未命中的文件再查正文。
# 入口文件（memory.md、dispatch-brief.md、AGENTS.md、.pi/）不在检索范围内。
# 用法: search.sh <关键词...>     多个关键词为 OR
set -euo pipefail

[ $# -gt 0 ] || { echo "用法: $0 <关键词...>" >&2; exit 2; }

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)
mapfile -t long_files < <(find "$root/memory" -path "$root/memory/active-tasks" -prune -o -name '*.md' -type f -print | sort)
mapfile -t short_files < <(find "$root/memory/active-tasks" -name '*.md' -type f 2>/dev/null | sort)

patterns=()
for word in "$@"; do patterns+=(-e "$word"); done

kw_hits=()
body_hits=()

for scope in 长期 短期; do
  if [ "$scope" = 长期 ]; then files=("${long_files[@]}"); else files=("${short_files[@]}"); fi
  for f in "${files[@]}"; do
    [ -n "$f" ] || continue
    rel=${f#"$root"/}
    mapfile -t items < <(awk '
      /^keywords:/ { inblock = 1; next }
      inblock && /^- / {
        sub(/^- /, "")
        gsub(/^\042|\042$/, ""); gsub(/^\047|\047$/, "")
        print; next
      }
      inblock { exit }
    ' "$f")
    hit=""
    for w in "$@"; do
      for item in "${items[@]}"; do
        if [[ ${item,,} == "${w,,}" ]]; then hit=$item; break 2; fi
      done
    done
    if [[ -n $hit ]]; then
      joined=""
      for item in "${items[@]}"; do joined+="${joined:+、}$item"; done
      type=$(awk -F': *' '/^type:/{print $2; exit}' "$f")
      kw_hits+=("$scope|$rel|${type:-unknown}|$joined")
      continue
    fi
    while IFS= read -r line; do
      body_hits+=("$scope|$rel|$line")
    done < <(rg -n --no-filename --fixed-strings --ignore-case --max-count 2 "${patterns[@]}" -- "$f" 2>/dev/null || true)
  done
done

if [ ${#kw_hits[@]} -eq 0 ] && [ ${#body_hits[@]} -eq 0 ]; then
  echo "未命中: $*"
  exit 1
fi

if [ ${#kw_hits[@]} -gt 0 ]; then
  echo "== keywords 命中 (${#kw_hits[@]}) =="
  for h in "${kw_hits[@]}"; do
    scope=${h%%|*}; rest=${h#*|}
    file=${rest%%|*}; rest=${rest#*|}
    type=${rest%%|*}; kw=${rest#*|}
    echo "[$scope $type] $file"
    echo "    $kw"
  done
fi

if [ ${#body_hits[@]} -gt 0 ]; then
  echo "== 正文命中 (${#body_hits[@]}) =="
  for h in "${body_hits[@]}"; do
    scope=${h%%|*}; rest=${h#*|}
    file=${rest%%|*}; line=${rest#*|}
    echo "  [$scope] $file:${line%%:*}  ${line#*:}"
  done
fi
