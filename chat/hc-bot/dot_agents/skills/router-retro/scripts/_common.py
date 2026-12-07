#!/usr/bin/env python3
"""Shared stdlib-only helpers for router-retro session history scripts."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

KEY_ARG_PRIORITY = (
    "command",
    "CommandLine",
    "path",
    "Path",
    "query",
    "Recipient",
    "Role",
    "TypeName",
    "Action",
    "StartLine",
    "EndLine",
    "toolSummary",
)


def local_tz() -> dt.tzinfo:
    return dt.datetime.now().astimezone().tzinfo or dt.timezone(dt.timedelta(hours=8))


def parse_local_time(value: str, tz: dt.tzinfo) -> dt.datetime:
    text = value.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return dt.datetime.strptime(text, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def parse_iso_ts(value: Any, tz: dt.tzinfo) -> dt.datetime | None:
    if isinstance(value, (int, float)):
        sec = value / 1000.0 if value > 1e12 else float(value)
        return dt.datetime.fromtimestamp(sec, tz=tz)
    if not isinstance(value, str) or not value:
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def fmt_dt(value: dt.datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else "-"


def fmt_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "-"
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}h{mins:02d}m{secs:02d}s"
    if mins:
        return f"{mins}m{secs:02d}s"
    return f"{secs}s"


def truncate_text(text: str, max_chars: int | None, collapse: bool = False) -> str:
    s = " ".join(text.split()) if collapse else text.strip()
    if max_chars is not None and max_chars > 0 and len(s) > max_chars:
        return s[: max_chars - 1] + "…"
    return s


def overlaps(start: dt.datetime | None, end: dt.datetime | None, since: dt.datetime, until: dt.datetime) -> bool:
    if start is None and end is None:
        return False
    s = start or end
    e = end or start
    assert s is not None and e is not None
    return e >= since and s <= until


def fmt_tool_counts(tool_counts: dict[str, int], limit: int = 4) -> str:
    if not tool_counts:
        return "-"
    items = sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    parts = [f"{k}:{v}" for k, v in items[:limit]]
    if len(items) > limit:
        parts.append(f"+{len(items) - limit}")
    return ", ".join(parts)


def summarize_tool_args(args: Any, max_chars: int | None = 200) -> str:
    """Format key parameters from a tool call argument dict or string."""
    if args is None or args == {} or args == "":
        return ""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return truncate_text(args, max_chars, collapse=True)
    if not isinstance(args, dict):
        return truncate_text(str(args), max_chars, collapse=True)

    ordered_keys = [k for k in KEY_ARG_PRIORITY if k in args]
    ordered_keys.extend(k for k in args if k not in ordered_keys)

    parts: list[str] = []
    budget = max_chars if (max_chars is not None and max_chars > 0) else None
    for k in ordered_keys:
        if k in ("Content", "Replacement", "Target", "content", "oldText", "newText") and budget:
            val_str = truncate_text(str(args[k]), min(80, budget), collapse=True)
        else:
            val = args[k]
            raw = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
            val_str = truncate_text(raw, min(160, budget) if budget else None, collapse=True)
        parts.append(f"{k}={val_str}")
        if len(parts) >= 4:
            break
    return truncate_text(", ".join(parts), budget, collapse=False)


def filter_and_trim_events(
    events: list[dict[str, Any]],
    roles: set[str] | None,
    tools: set[str] | None,
    max_chars: int | None,
) -> list[dict[str, Any]]:
    filtered: list[dict[str, Any]] = []
    for ev in events:
        role_l = (ev.get("role") or "").lower()
        if roles is not None and role_l not in roles:
            continue

        ev_tname = (ev.get("tool_name") or "").lower()
        ev_tcalls = ev.get("tool_calls") or []
        matching_tcalls = [tc for tc in ev_tcalls if (tc.get("name") or "").lower() in tools] if tools else ev_tcalls

        if tools is not None:
            if role_l == "toolresult":
                if ev_tname not in tools:
                    continue
            elif role_l == "assistant":
                if not matching_tcalls:
                    continue
            else:
                continue

        item = dict(ev)
        item["tool_calls"] = [
            {
                "name": tc["name"],
                "args_summary": summarize_tool_args(tc.get("args"), max_chars),
                "args": tc.get("args") if max_chars is None else None,
            }
            for tc in matching_tcalls
        ]
        if item.get("tool_args") is not None:
            item["tool_args_summary"] = summarize_tool_args(item["tool_args"], max_chars)
            if max_chars is not None:
                item.pop("tool_args", None)
        item["content"] = truncate_text(item.get("content") or "", max_chars, collapse=False)
        filtered.append(item)
    return filtered


def render_detail_markdown(session: dict[str, Any], events: list[dict[str, Any]]) -> str:
    src = session["source"]
    sid = session["id"]
    lines: list[str] = [
        f"# 会话详情：{src} `{sid}`",
        "",
        f"- **工作目录**：`{session.get('cwd') or '-'}`",
        f"- **模型**：`{session.get('model') or '-'}`"
        + (f" (thinking={session['thinking']})" if session.get("thinking") else ""),
        f"- **起止时间**：{session['first_ts']} – {session['last_ts']}（耗时 {fmt_duration(session.get('duration_s'))}）",
        f"- **工具统计**：{fmt_tool_counts(session.get('tool_calls') or {}, limit=12)}",
        f"- **展示记录数**：{len(events)} 条",
        "",
        "---",
        "",
    ]

    if not events:
        lines.append("无匹配过滤条件的记录。")
        return "\n".join(lines) + "\n"

    for ev in events:
        role = ev["role"]
        err_tag = " [ERROR]" if ev.get("is_error") else ""
        header = f"### #{ev['seq']} | `{ev['ts']}` | **{role}**{err_tag}"
        if ev.get("tool_name"):
            header += f" | tool: `{ev['tool_name']}`"
        lines.append(header)

        if ev.get("tool_args_summary"):
            lines.append(f"- **参数**: `{ev['tool_args_summary']}`")

        tcalls = ev.get("tool_calls") or []
        if tcalls:
            for tc in tcalls:
                args_s = tc.get("args_summary") or ""
                if args_s:
                    lines.append(f"- **调用工具** `{tc['name']}`: `{args_s}`")
                else:
                    lines.append(f"- **调用工具** `{tc['name']}`")

        body = ev.get("content") or ""
        if body:
            lines.append("")
            lines.append(body)
        lines.append("")

    return "\n".join(lines) + "\n"


def add_common_output_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--format", choices=["md", "json"], default="md", help="输出格式（默认 md）")
    p.add_argument("--output", help="输出文件路径（默认标准输出）")


def add_list_time_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--since", help="起始本地时间，如 '2026-11-26 14:00'")
    p.add_argument("--until", help="结束本地时间，默认当前时间")
    p.add_argument("--hours", type=float, default=4.0, help="未指定 --since 时的回溯小时数（默认 4）")


def add_show_args(p: argparse.ArgumentParser, id_help: str) -> None:
    p.add_argument("session_id", nargs="?", help=id_help)
    p.add_argument("--id", dest="id_flag", help=f"同 session_id（支持 --id <id> 形式）")
    p.add_argument("--role", help="按 role 过滤，逗号分隔，如 user,assistant,toolResult")
    p.add_argument("--tool", help="按工具名过滤，逗号分隔，如 bash,run_command")
    p.add_argument("--max-chars", type=int, default=500, help="每条正文/参数最大字符数（默认 500，0 表示不截断）")
    p.add_argument("--full", action="store_true", help="输出完整内容不截断（覆盖 --max-chars）")


def normalize_argv(argv: list[str]) -> list[str]:
    if not argv:
        return ["list"]
    first = argv[0]
    if first in ("list", "show", "-h", "--help"):
        return argv
    if "--id" in argv:
        return ["show", *argv]
    return ["list", *argv]


def resolve_window(args: argparse.Namespace, tz: dt.tzinfo) -> tuple[dt.datetime, dt.datetime]:
    until = parse_local_time(args.until, tz) if args.until else dt.datetime.now(tz=tz)
    since = parse_local_time(args.since, tz) if args.since else (until - dt.timedelta(hours=args.hours))
    if since > until:
        raise ValueError("--since 晚于 --until")
    return since, until


def write_output(text: str, output_path: str | None) -> None:
    if output_path:
        Path(output_path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def format_show_output(session: dict[str, Any], args: argparse.Namespace) -> str:
    roles = {r.strip().lower() for r in args.role.split(",") if r.strip()} if args.role else None
    tools = {t.strip().lower() for t in args.tool.split(",") if t.strip()} if args.tool else None
    max_chars = None if (args.full or args.max_chars <= 0) else args.max_chars

    raw_events = session.pop("events", [])
    events = filter_and_trim_events(raw_events, roles, tools, max_chars)
    if args.format == "json":
        return json.dumps({"session": session, "events": events}, ensure_ascii=False, indent=2) + "\n"
    return render_detail_markdown(session, events)
