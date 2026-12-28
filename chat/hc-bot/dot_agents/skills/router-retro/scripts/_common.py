#!/usr/bin/env python3
"""Shared stdlib-only helpers for router-retro session history scripts."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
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
    return e >= since and s < until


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
        content = (item.get("content") or "").strip()
        item["content"] = truncate_text(content, max_chars)
        item["truncated"] = item["content"] != content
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
        if ev.get("identity"):
            header += " [待核实]"
        if ev.get("redacted"):
            header += " [已隐藏]"
        if ev.get("truncated"):
            header += " [已截断]"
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
    p.add_argument("--since", help="与 --until 一起限定事件窗口，默认展示整个会话")
    p.add_argument("--until", help="不含截止时刻")
    p.add_argument("--candidates", action="store_true", help="仅显示待核实的人工输入候选")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--answers", action="store_true", help="仅显示配对成功的 Pi 问答候选")
    modes.add_argument("--deliveries", action="store_true", help="仅显示交付线索正文，不含工具参数")
    modes.add_argument("--lessons", action="store_true", help="仅显示经验线索正文，不含工具参数")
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


def show_window(parser, args, tz):
    if (args.answers or args.deliveries) and (args.candidates or args.tool or args.role or args.output):
        parser.error("--answers / --deliveries 不与其他筛选或 --output 同用")
    if args.lessons and (args.candidates or args.tool or args.role not in (None, "assistant") or args.output):
        parser.error("--lessons 只支持 assistant 和标准输出")
    if args.candidates and (args.tool or args.role not in (None, "user") or args.output):
        parser.error("--candidates 只支持 user 和标准输出")
    if args.since is None and args.until is None:
        return None
    if not args.since or not args.until:
        parser.error("show 须同时提供 --since 与 --until")
    try:
        return resolve_window(args, tz)
    except ValueError as exc:
        parser.error(str(exc))


def write_output(text: str, output_path: str | None) -> None:
    if output_path:
        Path(output_path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


AUTOMATED = re.compile(
    r"<hc\b|<(?:system|notification|task-notification|subagent)\b|"
    r"\[(?:system|notification|artifact|open artifacts|subagent|系统通知)\b|"
    r"你是 hc-bot 专用定时 Router|Your bot home is\b|系统通知[:：]|"
    r"(?:cwd:[^\n]+\n)?汇报[:：]\s*hc send ", re.I,
)
LESSON = re.compile(r"memory_note|根因|踩坑|误判|不支持|绕过|反例|复现后|workaround|root cause", re.I)
SENSITIVE = re.compile(
    r"--success\b|\bbearer\s+|-----BEGIN .*PRIVATE KEY|"
    r"(?:token|password|secret|api[_-]?key|authorization|密码|密钥|口令)[\"']?\s*[:=：]", re.I,
)
FORGET = re.compile(r'(?<!不要)(?<!别)忘(?:掉|记)(?!范围|记录|请求|机制)|不要再记|别再记|\bforget\s+', re.I)
REVOKE = re.compile(r'撤权(?!和|、|记录|范围|检查)|撤回|撤销|取消授权|不再授权|不再允许|\b(?:revoke|withdraw)\s+', re.I)


def privacy_hold(text):
    if FORGET.search(text):
        return 'forget'
    if REVOKE.search(text):
        return 'withdrawal'
    return None


def input_candidates(events):
    for ev in events:
        if ev["role"] != "user":
            continue
        text = ev["content"].strip()
        quoted = False
        while receipt := RECEIPT_PREFIX.match(text):
            quoted = True
            text = text[receipt.end():].lstrip()
        if (quoted and not text) or AUTOMATED.match(text):
            continue
        redacted = bool(SENSITIVE.search(text))
        yield dict(ev, content="" if redacted else text, redacted=redacted,
                   identity="unverified", quoted_receipt=quoted)


def format_show_output(session: dict[str, Any], args: argparse.Namespace) -> str:
    roles = {r.strip().lower() for r in args.role.split(",") if r.strip()} if args.role else None
    tools = {t.strip().lower() for t in args.tool.split(",") if t.strip()} if args.tool else None
    max_chars = None if (args.full or args.max_chars <= 0) else args.max_chars

    raw_events = session.pop("events", [])
    answers = session.pop("_answers", [])
    if args.answers:
        raw_events = answers
    if args.candidates or args.lessons or args.answers or args.deliveries or roles == {"user"}:
        session.pop("step_error_samples", None)
    if args.lessons or args.deliveries:
        refs = set(session["lesson_refs" if args.lessons else "delivery_refs"])
        position = "line" if session["source"] == "pi" else "seq"
        raw_events = [ev for ev in raw_events if ev.get(position) in refs]
        for ev in raw_events:
            ev["tool_calls"] = []
            ev.pop("tool_args", None)
            ev["redacted"] = bool(SENSITIVE.search(ev["content"]))
            if ev["redacted"]:
                ev["content"] = ""
    if args.candidates:
        raw_events = list(input_candidates(raw_events))
    events = filter_and_trim_events(raw_events, roles, tools, max_chars)
    if args.format == "json":
        return json.dumps({"session": session, "events": events}, ensure_ascii=False, indent=2) + "\n"
    return render_detail_markdown(session, events)


HC_FROM = re.compile(r'^<hc from="(t[a-z0-9]+)(?:\s[^"]*)?"[^>]*>\s*')
STATUS = re.compile(r'(DONE|BLOCKED|NEED_APPROVAL|CHANGES_REQUESTED|APPROVED_CLEANED)\s*\|')
RECEIPT_PREFIX = re.compile(r'<hc\b[\s\S]*?</hc>|' + STATUS.pattern + r'[^\r\n]*')
REVIEW_ACTION = re.compile(
    r'(?P<blind>盲评|盲测|\bblind (?:review|eval))|(?P<rereview>复审|再审|\bre-?review\b)'
    r'|(?P<review>审查|评审|审核|(?<![./_-])\breview\b(?![./_-]))', re.I,
)


def assignment(text: str, ts: dt.datetime | None) -> dict[str, Any]:
    text = text.strip()
    sender = HC_FROM.match(text)
    body = text[sender.end():] if sender else text
    home = re.match(r'Your bot home is\s+[`\'"]?[^\n]+?/bots/([a-z][\w-]*)\b', body)
    report = re.search(r'^汇报[:：]\s*hc send (t[a-z0-9]+)\b', body, re.M)
    if not home and (sender or report):
        header = re.split(r'^--- 用户(?:消息|原话) ---\r?$', body, maxsplit=1, flags=re.M)[0][:450]
        roles = set(re.findall(r"/bots/([a-z][\w-]*)/SOUL\.md\b", header))
        role = roles.pop() if len(roles) == 1 else ""
    else:
        role = home[1] if home else ""
    boundary = re.search(r'^任务边界[:：](.*)', body, re.M)
    action = (boundary and REVIEW_ACTION.search(boundary[1])) or REVIEW_ACTION.search(body)
    return {
        "role": role,
        "parent": sender[1] if sender else report[1] if report else "",
        "purpose": action.lastgroup if action else "unknown",
        "ts": ts.isoformat() if ts else "",
    }


def record_receipt(receipts: dict[str, list[str]], text: str) -> None:
    text = text.strip()
    sender = HC_FROM.match(text)
    if sender and (tag := STATUS.match(text, sender.end())):
        tags = receipts.setdefault(sender[1], [])
        if tag[1] not in tags:
            tags.append(tag[1])


class DeliveryRefs:
    """Keep each incoming handoff and each turn's last visible reply, even at a window cut."""

    def __init__(self):
        self.refs = []
        self.pending = None

    def user(self, pos, text):
        self.finish()
        if HC_FROM.match(text.strip()) or STATUS.match(text.strip()):
            self.refs.append(pos)

    def assistant(self, pos, text, calls):
        for call in calls:
            args = call.get("args")
            if call["name"] in ("bash", "run_command") and isinstance(args, dict):
                command = args.get("command") or args.get("CommandLine")
                if isinstance(command, str) and re.search(r"\bhc\s+send\s+", command):
                    self.finish()
                    self.refs.append(pos)
                    return
        if text.strip():
            self.pending = pos
        if not calls or STATUS.match(text.strip()):
            self.finish()

    def finish(self):
        if self.pending is not None:
            self.refs.append(self.pending)
            self.pending = None
        return self.refs
