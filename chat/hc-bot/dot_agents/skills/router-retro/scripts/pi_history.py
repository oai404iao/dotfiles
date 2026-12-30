#!/usr/bin/env python3
"""Read-only Pi JSONL session history parser (list & show)."""

from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common

PI_SESSIONS_DIR = Path.home() / ".local/state/pi/agent/sessions"

TEST_CMD_RE = re.compile(
    r"(?:^|[\s;&|(/])("
    r"pytest|py\.test|unittest|vitest|jest|mocha|playwright|"
    r"cargo\s+test|go\s+test|pnpm\s+test|npm\s+test|"
    r"check-[a-z0-9_-]+\.sh|check-[a-z0-9_-]+\.mjs|"
    r"basedpyright|mypy|pyright|ruff\s+check|eslint|tsc\b"
    r")"
)


def iter_pi_files(include_subagents: bool) -> list[Path]:
    if not PI_SESSIONS_DIR.is_dir():
        return []
    files = list(PI_SESSIONS_DIR.glob("*.jsonl"))
    if include_subagents:
        files.extend(PI_SESSIONS_DIR.glob("*.subagents/*/sessions/*.jsonl"))
    return sorted(files)


def extract_pi_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            item["text"]
            for item in content
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)
        ]
        return "\n".join(p for p in parts if p)
    return ""


QUESTION_TOOL = "ask_user_question"


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def paired_answers(request, obj, ts, line, seq):
    question_line, parent, asked, questions = request
    msg = obj["message"]
    details = msg.get("details")
    if (not ts or not asked or asked > ts or obj.get("parentId") != parent
            or msg.get("isError") is not False or not isinstance(details, dict)
            or details.get("cancelled") is not False or details.get("error")
            or not isinstance(questions, list) or not 1 <= len(questions) <= 4
            or not isinstance(details.get("answers"), list)):
        return []
    events = []
    seen = set()
    for item in details["answers"]:
        index = item.get("questionIndex") if isinstance(item, dict) else None
        if type(index) is not int or not 0 <= index < len(questions) or index in seen:
            return []
        seen.add(index)
        q = questions[index]
        if (not isinstance(q, dict) or not nonempty(q.get("question"))
                or item.get("question") != q["question"] or not isinstance(q.get("options"), list)):
            return []
        labels = [opt.get("label") for opt in q["options"] if isinstance(opt, dict)]
        if (len(labels) != len(q["options"]) or not 2 <= len(labels) <= 4
                or not all(map(nonempty, labels)) or len(set(labels)) != len(labels)):
            return []
        kind, answer = item.get("kind"), item.get("answer")
        multi = q.get("multiSelect", False)
        selected = item.get("selected", [])
        if kind == "multi":
            if (multi is not True or not isinstance(selected, list) or not all(v in labels for v in selected)
                    or len(set(selected)) != len(selected) or not (selected or nonempty(answer))
                    or (answer is not None and not nonempty(answer))):
                return []
        elif (multi is not False or selected or kind not in ("custom", "option") or not nonempty(answer)
              or (kind == "option" and answer not in labels)):
            return []
        notes, global_note = item.get("notes", ""), details.get("globalNote", "")
        parts = [q["question"], *labels, answer or "", notes, global_note]
        if not all(isinstance(v, str) for v in parts):
            return []
        if any(common.AUTOMATED.match(v.strip()) or common.RECEIPT_PREFIX.match(v.strip()) for v in parts):
            return []
        redacted = any(common.SENSITIVE.search(v) for v in parts)
        body = dict(question=q["question"], options=labels, selected=selected, answer=answer,
                    notes=notes, globalNote=global_note)
        events.append(dict(seq=seq, line=line, ts=ts.isoformat(), role="toolResult", tool_name=QUESTION_TOOL,
                           question_line=question_line, question_index=index, kind=kind, identity="unverified",
                           redacted=redacted, content="" if redacted else json.dumps(body, ensure_ascii=False)))
    return events


def parse_pi_file(path: Path, tz: dt.tzinfo, collect_events: bool = False,
                 window: tuple[dt.datetime, dt.datetime] | None = None) -> dict[str, Any] | None:
    session_id = path.stem
    cwd = ""
    models: list[str] = []
    thinking = ""
    first_ts: dt.datetime | None = None
    last_ts: dt.datetime | None = None
    user_turns = 0
    assistant_turns = 0
    lesson_refs = []
    deliveries = common.DeliveryRefs()
    requests = {}
    answers = []
    answer_refs = []
    bash_calls = 0
    test_cmds = 0
    tool_results = 0
    error_tool_results = 0
    error_stops = 0
    tool_counts: dict[str, int] = {}
    assignment = {}
    receipts: dict[str, list[str]] = {}
    events: list[dict[str, Any]] = []
    seq = 0

    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line, raw in enumerate(f, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    if window:
                        print(f"采集不完整：{path.name}:{line} JSON 损坏", file=sys.stderr)
                    continue

                ev_ts = common.parse_iso_ts(obj.get("timestamp"), tz)
                ev_type = obj.get("type")
                if ev_type == "session":
                    if line != 1 or not nonempty(obj.get('id')):
                        return None
                    session_id = obj['id']
                    cwd = obj.get("cwd") or cwd
                elif ev_type == "thinking_level_change" and not window:
                    thinking = obj.get("thinkingLevel") or thinking
                elif ev_type == "message":
                    msg = obj.get("message") or {}
                    mts = ev_ts or common.parse_iso_ts(msg.get("timestamp"), tz)
                    if not assignment and msg.get("role") == "user" and (not window or mts and mts < window[1]):
                        assignment = common.assignment(extract_pi_text(msg.get("content")), mts)
                    seq += 1
                    role = msg.get("role") or "unknown"
                    if role == "assistant" and isinstance(msg.get("content"), list) and msg.get("stopReason") not in ("error", "aborted"):
                        for call in msg["content"]:
                            if not isinstance(call, dict) or call.get("type") != "toolCall" or call.get("name") != QUESTION_TOOL:
                                continue
                            key, args = call.get("id"), call.get("arguments")
                            if nonempty(key) and nonempty(obj.get("id")) and isinstance(args, dict):
                                requests[key] = None if key in requests else (line, obj["id"], mts, args.get("questions"))
                    is_answer = role == "toolResult" and msg.get("toolName") == QUESTION_TOOL
                    key = msg.get("toolCallId")
                    request = requests.pop(key, None) if is_answer and nonempty(key) else None
                    if window and not mts and (role == "user" or is_answer):
                        print(f"采集不完整：{path.name}:{line} 缺少时间", file=sys.stderr)
                    if window and not (mts and window[0] <= mts < window[1]):
                        continue
                    if mts:
                        if first_ts is None or mts < first_ts:
                            first_ts = mts
                        if last_ts is None or mts > last_ts:
                            last_ts = mts
                    content = msg.get("content")
                    text_body = extract_pi_text(content) if collect_events or role in ("user", "assistant") else ""

                    if role == "user":
                        user_turns += 1
                        deliveries.user(line, text_body)
                        common.record_receipt(receipts, text_body)
                        if collect_events:
                            events.append(
                                {
                                    "seq": seq,
                                    "ts": mts.isoformat() if mts else "-",
                                    "role": "user",
                                    "line": line,
                                    "tool_name": None,
                                    "tool_args": None,
                                    "tool_calls": [],
                                    "is_error": False,
                                    "content": text_body,
                                }
                            )
                    elif role == "toolResult":
                        tool_results += 1
                        if request and (paired := paired_answers(request, obj, mts, line, seq)):
                            answer_refs.append(line)
                            if collect_events:
                                answers.extend(paired)
                        is_err = bool(msg.get("isError"))
                        if is_err:
                            error_tool_results += 1
                        if collect_events:
                            events.append(
                                {
                                    "seq": seq,
                                    "ts": mts.isoformat() if mts else "-",
                                    "role": "toolResult",
                                    "line": line,
                                    "tool_name": msg.get("toolName") or "unknown",
                                    "tool_args": None,
                                    "tool_calls": [],
                                    "is_error": is_err,
                                    "content": text_body,
                                }
                            )
                    elif role == "assistant":
                        assistant_turns += 1
                        if common.LESSON.search(text_body):
                            lesson_refs.append(line)
                        is_err = msg.get("stopReason") == "error"
                        if is_err:
                            error_stops += 1
                        if msg.get("model"):
                            prov = msg.get("provider") or ""
                            model = f"{prov}/{msg['model']}".strip("/")
                            if model not in models:
                                models.append(model)
                        msg_tool_calls: list[dict[str, Any]] = []
                        if isinstance(content, list):
                            for item in content:
                                if isinstance(item, dict) and item.get("type") == "toolCall":
                                    tname = item.get("name") or "unknown"
                                    args = item.get("arguments") or {}
                                    tool_counts[tname] = tool_counts.get(tname, 0) + 1
                                    if tname == "bash":
                                        bash_calls += 1
                                        cmd = args.get("command") or "" if isinstance(args, dict) else ""
                                        if isinstance(cmd, str) and TEST_CMD_RE.search(cmd):
                                            test_cmds += 1
                                    msg_tool_calls.append({"name": tname, "args": args})
                        deliveries.assistant(line, text_body, msg_tool_calls)
                        if collect_events:
                            err_msg = msg.get("errorMessage") or ""
                            full_body = text_body
                            if is_err and err_msg and err_msg not in full_body:
                                full_body = f"{full_body}\n[error] {err_msg}".strip()
                            events.append(
                                {
                                    "seq": seq,
                                    "ts": mts.isoformat() if mts else "-",
                                    "role": "assistant",
                                    "line": line,
                                    "tool_name": None,
                                    "tool_args": None,
                                    "tool_calls": msg_tool_calls,
                                    "is_error": is_err,
                                    "content": full_body,
                                }
                            )
                    elif collect_events:
                        events.append(
                            {
                                "seq": seq,
                                "ts": mts.isoformat() if mts else "-",
                                "role": role,
                                "tool_name": None,
                                "tool_args": None,
                                "tool_calls": [],
                                "is_error": False,
                                "content": text_body,
                            }
                        )
    except OSError:
        return None

    dur = (last_ts - first_ts).total_seconds() if first_ts and last_ts else None
    result: dict[str, Any] = {
        "assignment": assignment,
        "receipts": receipts,
        "source": "pi",
        "id": session_id,
        "file": str(path),
        "is_subagent": ".subagents/" in str(path),
        "cwd": cwd,
        "model": ",".join(models),
        "thinking": thinking,
        "first_ts": common.fmt_dt(first_ts),
        "last_ts": common.fmt_dt(last_ts),
        "_first_dt": first_ts,
        "_last_dt": last_ts,
        "duration_s": round(dur, 1) if dur is not None else None,
        "user_turns": user_turns,
        "assistant_turns": assistant_turns,
        "lesson_refs": lesson_refs,
        "delivery_refs": deliveries.finish(),
        "answer_refs": answer_refs,
        "bash_calls": bash_calls,
        "test_cmds": test_cmds,
        "tool_results": tool_results,
        "error_tool_results": error_tool_results,
        "error_stops": error_stops,
        "tool_calls": tool_counts,
        "total_tool_calls": sum(tool_counts.values()),
    }
    if collect_events:
        result["events"] = events
        result["_answers"] = answers
    return result


def collect_pi_sessions(
    since: dt.datetime,
    until: dt.datetime,
    tz: dt.tzinfo,
    include_subagents: bool,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for path in iter_pi_files(include_subagents):
        parsed = parse_pi_file(path, tz, window=(since, until))
        if not parsed:
            print(f"采集不完整：无法读取 {path.name}", file=sys.stderr)
            continue
        if not common.overlaps(parsed.pop("_first_dt"), parsed.pop("_last_dt"), since, until):
            continue
        results.append(parsed)
    results.sort(key=lambda r: r["first_ts"])
    return results


def filename_id(path: Path) -> str:
    return path.stem.split('_', 1)[-1]


def pi_file_index(include_subagents: bool, *, legacy_messages=False) -> dict[str, Path | None]:
    claims = Counter()
    entries = []
    for path in iter_pi_files(include_subagents):
        name = filename_id(path)
        try:
            with path.open('rb') as stream:
                header = json.loads(stream.readline())
        except (OSError, ValueError):
            header = None
        sid = None
        if isinstance(header, dict):
            if header.get('type') == 'session':
                sid = header.get('id')
            elif legacy_messages and header.get('type') == 'message' and name == path.stem:
                sid = name
        valid = isinstance(sid, str) and re.fullmatch(r'[\w.-]+', sid)
        if not valid:
            sid = name
        claims.update({name, sid})
        entries.append((name, sid, path if valid else None))
    return {sid: path if claims[name] == claims[sid] == 1 else None for name, sid, path in entries}


def find_pi_candidates(query: str, include_subagents: bool) -> list[tuple[str, Path]]:
    candidates: list[tuple[str, Path]] = []
    for sid, path in pi_file_index(include_subagents, legacy_messages=True).items():
        if path is None:
            if sid.startswith(query):
                raise ValueError('Pi 会话身份冲突或文件头不可读')
            continue
        if sid.startswith(query) or (sid == filename_id(path) and path.stem.startswith(query)):
            candidates.append((sid, path))
    return candidates


def resolve_and_load_pi_session(query: str, tz: dt.tzinfo, include_subagents: bool, window=None) -> dict[str, Any]:
    candidates = find_pi_candidates(query, include_subagents)
    exact = [c for c in candidates if c[0] == query or c[1].stem == query]
    if len(exact) == 1:
        candidates = exact
    if not candidates:
        raise ValueError(f"未找到匹配 ID '{query}' 的 Pi 会话")
    if len(candidates) > 1:
        preview = ", ".join(sid[:16] for sid, _ in candidates[:8])
        raise ValueError(f"ID 前缀 '{query}' 匹配到 {len(candidates)} 个 Pi 会话，请提供更长前缀：{preview}")
    session = parse_pi_file(candidates[0][1], tz, collect_events=True, window=window)
    if session is None or session['id'] != candidates[0][0]:
        raise ValueError(f"无法读取 Pi 会话文件：{candidates[0][1]}")
    session.pop("_first_dt", None)
    session.pop("_last_dt", None)
    return session


def render_pi_table(pi_list: list[dict[str, Any]]) -> list[str]:
    if not pi_list:
        return ["无匹配会话。"]
    lines = [
        "| ID | 模型 | 起止时间 | 耗时 | 轮次 (U/A) | 工具调用统计 | 工作目录 |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for p in pi_list:
        short_id = p["id"][:8] + (" (sub)" if p["is_subagent"] else "")
        span = f"{p['first_ts'][11:16]}–{p['last_ts'][11:16]}"
        dur = common.fmt_duration(p["duration_s"])
        model = p["model"] or "-"
        if p["thinking"]:
            model = f"{model} ({p['thinking']})"
        turns = f"{p['user_turns']}/{p['assistant_turns']}"
        tools_str = common.fmt_tool_counts(p["tool_calls"])
        lines.append(f"| `{short_id}` | `{model}` | {span} | {dur} | {turns} | {tools_str} | `{p['cwd']}` |")
    return lines


def render_pi_list_markdown(payload: dict[str, Any]) -> str:
    meta = payload["window"]
    pi_list = payload["pi_sessions"]
    lines = [
        f"# Pi 会话摘要（{meta['since']} – {meta['until']}）",
        "",
        f"- **Pi 会话**：{len(pi_list)} 条",
        "",
        *render_pi_table(pi_list),
    ]
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读解析 Pi JSONL 会话（list / show <id>）")
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="按时间窗列出 Pi 会话摘要")
    common.add_list_time_args(p_list)
    p_list.add_argument("--include-subagents", action="store_true", help="包含 Pi subagent 会话")
    common.add_common_output_args(p_list)

    p_show = sub.add_parser("show", help="按 Pi session ID（支持前缀）还原单会话详情")
    common.add_show_args(p_show, "Pi session ID 或文件名前缀")
    p_show.add_argument("--include-subagents", action="store_true", help="包含 Pi subagent 会话")
    common.add_common_output_args(p_show)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(common.normalize_argv(sys.argv[1:] if argv is None else argv))
    tz = common.local_tz()

    if args.command == "show":
        query = (args.id_flag or args.session_id or "").strip()
        if not query:
            print("错误：show 模式需要传入会话 ID（如 show <id> 或 --id <id>）", file=sys.stderr)
            return 2
        window = common.show_window(parser, args, tz)
        try:
            session = resolve_and_load_pi_session(query, tz, args.include_subagents, window)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1
        common.write_output(common.format_show_output(session, args), args.output)
        return 0

    try:
        since, until = common.resolve_window(args, tz)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    payload = {
        "window": {"since": since.isoformat(sep=" "), "until": until.isoformat(sep=" ")},
        "pi_sessions": collect_pi_sessions(since, until, tz, args.include_subagents),
    }
    text = (
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_pi_list_markdown(payload)
    )
    common.write_output(text, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
