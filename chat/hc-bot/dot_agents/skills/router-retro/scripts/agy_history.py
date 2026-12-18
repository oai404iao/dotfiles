#!/usr/bin/env python3
"""Read-only agy SQLite (.db) session history parser (list & show)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common

AGY_CONV_DIR = Path.home() / ".gemini/antigravity-cli/conversations"

TOOL_NAME_RE = re.compile(rb"\b([a-z][a-z0-9_]{2,32})\b")

KNOWN_AGY_TOOLS = {
    "run_command",
    "read_file",
    "edit_file",
    "write_file",
    "search_web",
    "find_by_name",
    "grep_search",
    "list_dir",
    "invoke_subagent",
    "send_message",
    "command_status",
    "view_file",
    "replace_file_content",
    "ask_question",
    "update_steps",
    "manage_task",
    "manage_subagents",
    "define_subagent",
    "schedule",
    "run_workflow",
    "swarm",
}


def read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    res = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, pos
        shift += 7
    return res, pos


def parse_pb_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    pos = 0
    fields: list[tuple[int, int, Any]] = []
    n = len(buf)
    while pos < n:
        tag, pos = read_varint(buf, pos)
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            val, pos = read_varint(buf, pos)
            fields.append((fn, wt, val))
        elif wt == 1:
            if pos + 8 > n:
                break
            fields.append((fn, wt, buf[pos : pos + 8]))
            pos += 8
        elif wt == 2:
            ln, pos = read_varint(buf, pos)
            if pos + ln > n:
                break
            fields.append((fn, wt, buf[pos : pos + ln]))
            pos += ln
        elif wt == 5:
            if pos + 4 > n:
                break
            fields.append((fn, wt, buf[pos : pos + 4]))
            pos += 4
        else:
            break
    return fields


def pb_str(val: Any) -> str:
    return val.decode("utf-8", errors="replace") if isinstance(val, bytes) else ""


def decode_agy_tool_call_msg(buf: bytes) -> dict[str, Any] | None:
    name = ""
    raw_args = ""
    call_id = ""
    for fn, wt, val in parse_pb_fields(buf):
        if wt == 2:
            if fn == 1:
                call_id = pb_str(val)
            elif fn == 2:
                name = pb_str(val)
            elif fn == 3:
                raw_args = pb_str(val)
    if not name:
        return None
    parsed_args: Any = raw_args
    if raw_args:
        try:
            parsed_args = json.loads(raw_args)
        except json.JSONDecodeError:
            parsed_args = raw_args
    return {"id": call_id, "name": name, "args": parsed_args}


def decode_agy_step_meta(
    metadata: bytes | None, tz: dt.tzinfo
) -> tuple[dt.datetime | None, int | None, dict[str, Any] | None]:
    """Return (timestamp, model_id, tool_call) from step metadata protobuf."""
    if not metadata:
        return None, None, None
    ts: dt.datetime | None = None
    model_id: int | None = None
    tool_call: dict[str, Any] | None = None

    for fn, wt, val in parse_pb_fields(metadata):
        if fn == 1 and wt == 2:
            stamp = {k: v for k, wire, v in parse_pb_fields(val) if wire == 0}
            seconds = stamp.get(1, 0)
            if 1_500_000_000 < seconds < 2_500_000_000:
                ts = dt.datetime.fromtimestamp(seconds, tz=tz) + dt.timedelta(microseconds=stamp.get(2, 0) // 1000)
        elif fn == 11 and wt == 0 and isinstance(val, int):
            model_id = val
        elif fn == 9 and wt == 2 and model_id is None:
            for sfn, swt, sval in parse_pb_fields(val):
                if sfn == 1 and swt == 0 and isinstance(sval, int):
                    model_id = sval
        elif fn == 4 and wt == 2:
            tc = decode_agy_tool_call_msg(val)
            if tc:
                tool_call = tc
    return ts, model_id, tool_call


def decode_agy_tool_name(payload: bytes | None) -> str | None:
    if not payload:
        return None
    for fn, wt, val in parse_pb_fields(payload):
        if fn == 5 and wt == 2:
            _, _, tc = decode_agy_step_meta(val, dt.timezone.utc)
            if tc and tc.get("name"):
                return tc["name"]
        if wt == 2 and isinstance(val, bytes):
            for m in TOOL_NAME_RE.finditer(val):
                token = m.group(1).decode("ascii", errors="ignore")
                if token in KNOWN_AGY_TOOLS:
                    return token
    for m in TOOL_NAME_RE.finditer(payload[:512]):
        token = m.group(1).decode("ascii", errors="ignore")
        if "_" in token and not token.startswith("call_"):
            return token
    return None


def decode_agy_error(raw: Any, max_len: int | None = 140) -> str:
    if not raw:
        return ""
    text = ""
    if isinstance(raw, bytes):
        for _, wt, val in parse_pb_fields(raw):
            if wt == 2 and isinstance(val, bytes):
                decoded = val.decode("utf-8", errors="replace").strip()
                if decoded:
                    text = decoded
                    break
        if not text:
            text = raw.decode("utf-8", errors="replace")
    elif isinstance(raw, str):
        text = raw
    return common.truncate_text(text, max_len, collapse=True)


def decode_agy_step_detail(
    idx: int,
    step_type: int,
    status: int,
    metadata: bytes | None,
    payload: bytes | None,
    err_raw: Any,
    tz: dt.tzinfo,
) -> tuple[dict[str, Any] | None, int | None]:
    """Decode one agy step row into a normalized event dict and optional model_id."""
    ts, model_id, meta_tc = decode_agy_step_meta(metadata, tz)
    ts_str = ts.isoformat() if ts else "-"
    fields = parse_pb_fields(payload) if payload else []

    if step_type == 14:
        text = ""
        for fn, wt, val in fields:
            if fn == 19 and wt == 2:
                for sfn, swt, sval in parse_pb_fields(val):
                    if sfn == 2 and swt == 2:
                        text = pb_str(sval)
                        break
                    if sfn == 3 and swt == 2 and not text:
                        for ssfn, sswt, ssval in parse_pb_fields(sval):
                            if ssfn == 1 and sswt == 2:
                                text = pb_str(ssval)
                                break
        return (
            {
                "seq": idx,
                "ts": ts_str,
                "role": "user",
                "tool_name": None,
                "tool_args": None,
                "tool_calls": [],
                "is_error": False,
                "content": text,
            },
            model_id,
        )

    if step_type == 15:
        text = ""
        tool_calls: list[dict[str, Any]] = []
        for fn, wt, val in fields:
            if fn == 20 and wt == 2:
                for sfn, swt, sval in parse_pb_fields(val):
                    if sfn in (1, 8) and swt == 2 and not text:
                        text = pb_str(sval)
                    elif sfn == 7 and swt == 2:
                        tc = decode_agy_tool_call_msg(sval)
                        if tc:
                            tool_calls.append({"name": tc["name"], "args": tc["args"]})
        return (
            {
                "seq": idx,
                "ts": ts_str,
                "role": "assistant",
                "tool_name": None,
                "tool_args": None,
                "tool_calls": tool_calls,
                "is_error": False,
                "content": text,
            },
            model_id,
        )

    if step_type == 132:
        tname = meta_tc["name"] if meta_tc else (decode_agy_tool_name(payload) or "unknown")
        targs = meta_tc["args"] if meta_tc else None
        output_text = ""
        for fn, wt, val in fields:
            if fn == 5 and wt == 2 and (not meta_tc or targs is None):
                _, p_mid, p_tc = decode_agy_step_meta(val, tz)
                if model_id is None:
                    model_id = p_mid
                if p_tc:
                    tname = p_tc["name"]
                    targs = p_tc["args"]
            elif fn == 140 and wt == 2:
                kv_args: dict[str, str] = {}
                for sfn, swt, sval in parse_pb_fields(val):
                    if sfn == 1 and swt == 2:
                        k, v = "", ""
                        for ssfn, sswt, ssval in parse_pb_fields(sval):
                            if ssfn == 1 and sswt == 2:
                                k = pb_str(ssval)
                            elif ssfn == 2 and sswt == 2:
                                v = pb_str(ssval)
                        if k:
                            kv_args[k] = v
                    elif sfn == 2 and swt == 2:
                        for ssfn, sswt, ssval in parse_pb_fields(sval):
                            if ssfn == 1 and sswt == 2 and not output_text:
                                output_text = pb_str(ssval)
                        if not output_text:
                            output_text = pb_str(sval)
                if targs is None and kv_args:
                    targs = kv_args
        err_text = decode_agy_error(err_raw, max_len=None)
        if err_text and err_text not in output_text:
            output_text = f"{output_text}\n[error] {err_text}".strip()
        return (
            {
                "seq": idx,
                "ts": ts_str,
                "role": "toolResult",
                "tool_name": tname,
                "tool_args": targs,
                "tool_calls": [],
                "is_error": bool(err_text),
                "content": output_text,
            },
            model_id,
        )

    if step_type == 101:
        sys_text = ""
        tag = ""
        for fn, wt, val in fields:
            if fn == 114 and wt == 2:
                for sfn, swt, sval in parse_pb_fields(val):
                    if sfn == 1 and swt == 2:
                        sys_text = pb_str(sval)
                    elif sfn == 3 and swt == 2:
                        tag = pb_str(sval)
        label = f"[{tag}] " if tag else ""
        return (
            {
                "seq": idx,
                "ts": ts_str,
                "role": "system",
                "tool_name": None,
                "tool_args": None,
                "tool_calls": [],
                "is_error": False,
                "content": f"{label}{sys_text}".strip(),
            },
            model_id,
        )

    if step_type == 17:
        err_text = decode_agy_error(err_raw, max_len=None)
        if not err_text:
            for fn, wt, val in fields:
                if fn == 24 and wt == 2:
                    for sfn, swt, sval in parse_pb_fields(val):
                        if sfn == 3 and swt == 2:
                            for ssfn, sswt, ssval in parse_pb_fields(sval):
                                if ssfn == 2 and sswt == 2:
                                    err_text = pb_str(ssval)
                                    break
        return (
            {
                "seq": idx,
                "ts": ts_str,
                "role": "error",
                "tool_name": None,
                "tool_args": None,
                "tool_calls": [],
                "is_error": True,
                "content": err_text or f"step_type=17 status={status}",
            },
            model_id,
        )

    return None, model_id


def parse_agy_db(db_path: Path, tz: dt.tzinfo, collect_events: bool = False,
                 window: tuple[dt.datetime, dt.datetime] | None = None) -> dict[str, Any] | None:
    cascade_id = db_path.stem
    cwd = ""
    parent_session = ""
    model_ids: set[int] = set()
    total_steps = 0
    user_steps = 0
    assistant_steps = 0
    lesson_refs = []
    deliveries = common.DeliveryRefs()
    error_steps = 0
    tool_steps = 0
    incomplete_steps = 0
    step_error_samples: list[str] = []
    tool_counts: dict[str, int] = {}
    first_ts: dt.datetime | None = None
    last_ts: dt.datetime | None = None
    assignment = {}
    receipts: dict[str, list[str]] = {}
    events: list[dict[str, Any]] = []

    try:
        st = db_path.stat()
    except OSError:
        return None

    uri = f"file:{db_path}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    except sqlite3.Error:
        return None

    try:
        cur = conn.cursor()
        row_meta = cur.execute("SELECT cascade_id FROM trajectory_meta LIMIT 1").fetchone()
        if row_meta and row_meta[0]:
            cascade_id = row_meta[0]

        blob_row = cur.execute("SELECT data FROM trajectory_metadata_blob WHERE id='main' LIMIT 1").fetchone()
        if blob_row and blob_row[0]:
            for fn, wt, value in parse_pb_fields(blob_row[0]):
                if fn == 5 and wt == 2 and re.fullmatch(rb"[a-f0-9-]{36}", value):
                    parent_session = pb_str(value)
            uris = re.findall(rb"file://([^\x00-\x1f\x7f\"'<>]+)", blob_row[0])
            if uris:
                cwd = uris[0].decode("utf-8", errors="replace")

        for idx, step_type, status, metadata, payload, err_raw in cur.execute(
            "SELECT idx, step_type, status, metadata, step_payload, error_details FROM steps ORDER BY idx"
        ):
            ts, mid, meta_tc = decode_agy_step_meta(metadata, tz)
            if window and step_type == 14 and not ts:
                print(f"采集不完整：{db_path.name}:{idx} 缺少时间", file=sys.stderr)
            inside = not window or (ts and window[0] <= ts < window[1])
            if step_type == 14 and (inside or (not assignment and window and ts and ts < window[0])):
                user, _ = decode_agy_step_detail(idx, step_type, status, metadata, payload, err_raw, tz)
                if not assignment:
                    assignment = common.assignment(user["content"], ts)
                if inside:
                    deliveries.user(idx, user["content"])
                    common.record_receipt(receipts, user["content"])
            if not inside:
                continue
            total_steps += 1
            if status != 3:
                incomplete_steps += 1
            if collect_events and err_raw and len(step_error_samples) < 3:
                err_msg = decode_agy_error(err_raw)
                if err_msg and err_msg not in step_error_samples:
                    step_error_samples.append(err_msg)

            if mid is not None:
                model_ids.add(mid)
            if ts:
                if first_ts is None or ts < first_ts:
                    first_ts = ts
                if last_ts is None or ts > last_ts:
                    last_ts = ts

            if step_type == 14:
                user_steps += 1
            elif step_type == 15:
                assistant_steps += 1
            elif step_type == 17:
                error_steps += 1
            elif step_type == 132:
                tool_steps += 1
                tname = meta_tc["name"] if meta_tc else decode_agy_tool_name(payload)
                tname = tname or "unknown"
                tool_counts[tname] = tool_counts.get(tname, 0) + 1

            if collect_events or step_type == 15:
                ev, detail_mid = decode_agy_step_detail(idx, step_type, status, metadata, payload, err_raw, tz)
                if detail_mid is not None:
                    model_ids.add(detail_mid)
                if step_type == 15 and ev:
                    deliveries.assistant(idx, ev["content"], ev["tool_calls"])
                    if common.LESSON.search(ev["content"]):
                        lesson_refs.append(idx)
                if collect_events and ev is not None:
                    events.append(ev)
    except sqlite3.Error:
        return None
    finally:
        conn.close()

    if not window and first_ts is None and last_ts is None:
        mtime_dt = dt.datetime.fromtimestamp(st.st_mtime, tz=tz)
        first_ts = mtime_dt
        last_ts = mtime_dt

    dur = (last_ts - first_ts).total_seconds() if first_ts and last_ts else None
    model_str = ",".join(f"model#{m}" for m in sorted(model_ids)) if model_ids else "-"
    result: dict[str, Any] = {
        "assignment": assignment,
        "receipts": receipts,
        "source": "agy",
        "id": cascade_id,
        "cascade_id": cascade_id,
        "is_subagent": bool(parent_session),
        "parent_session": parent_session,
        "db_file": str(db_path),
        "cwd": cwd,
        "model": model_str,
        "first_ts": common.fmt_dt(first_ts),
        "last_ts": common.fmt_dt(last_ts),
        "_first_dt": first_ts,
        "_last_dt": last_ts,
        "duration_s": round(dur, 1) if dur is not None else None,
        "total_steps": total_steps,
        "user_steps": user_steps,
        "assistant_steps": assistant_steps,
        "lesson_refs": lesson_refs,
        "delivery_refs": deliveries.finish(),
        "tool_steps": tool_steps,
        "error_steps": error_steps,
        "incomplete_steps": incomplete_steps,
        "tool_calls": tool_counts,
        "total_tool_calls": sum(tool_counts.values()),
    }
    if collect_events:
        result["step_error_samples"] = step_error_samples
        result["events"] = events
    return result


def collect_agy_sessions(since: dt.datetime, until: dt.datetime, tz: dt.tzinfo) -> list[dict[str, Any]]:
    if not AGY_CONV_DIR.is_dir():
        return []
    results: list[dict[str, Any]] = []
    for db_path in sorted(AGY_CONV_DIR.glob("*.db")):
        parsed = parse_agy_db(db_path, tz, window=(since, until))
        if not parsed:
            print(f"采集不完整：无法读取 {db_path.name}", file=sys.stderr)
            continue
        if not common.overlaps(parsed.pop("_first_dt"), parsed.pop("_last_dt"), since, until):
            continue
        results.append(parsed)
    results.sort(key=lambda r: r["first_ts"])
    return results


def find_agy_candidates(query: str) -> list[tuple[str, Path]]:
    if not AGY_CONV_DIR.is_dir():
        return []
    return [
        (db_path.stem, db_path)
        for db_path in sorted(AGY_CONV_DIR.glob("*.db"))
        if db_path.stem == query or db_path.stem.startswith(query)
    ]


def resolve_and_load_agy_session(query: str, tz: dt.tzinfo, window=None) -> dict[str, Any]:
    candidates = find_agy_candidates(query)
    exact = [c for c in candidates if c[0] == query]
    if len(exact) == 1:
        candidates = exact
    if not candidates:
        raise ValueError(f"未找到匹配 ID '{query}' 的 agy 会话")
    if len(candidates) > 1:
        preview = ", ".join(cid[:16] for cid, _ in candidates[:8])
        raise ValueError(f"ID 前缀 '{query}' 匹配到 {len(candidates)} 个 agy 会话，请提供更长前缀：{preview}")
    session = parse_agy_db(candidates[0][1], tz, collect_events=True, window=window)
    if session is None:
        raise ValueError(f"无法读取 agy 数据库：{candidates[0][1]}")
    session.pop("_first_dt", None)
    session.pop("_last_dt", None)
    return session


def render_agy_table(agy_list: list[dict[str, Any]]) -> list[str]:
    if not agy_list:
        return ["无匹配会话。"]
    lines = [
        "| Cascade ID | 模型 | 起止时间 | 耗时 | Steps (U/A/T/E) | 工具调用统计 | 工作目录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for a in agy_list:
        short_id = a["cascade_id"][:8]
        span = f"{a['first_ts'][11:16]}–{a['last_ts'][11:16]}"
        dur = common.fmt_duration(a["duration_s"])
        counts = f"{a['total_steps']} ({a['user_steps']}/{a['assistant_steps']}/{a['tool_steps']}/{a['error_steps']})"
        tools_str = common.fmt_tool_counts(a["tool_calls"])
        lines.append(
            f"| `{short_id}` | `{a['model']}` | {span} | {dur} | {counts} | {tools_str} | `{a['cwd'] or '-'}` |"
        )
    return lines


def render_agy_list_markdown(payload: dict[str, Any]) -> str:
    meta = payload["window"]
    agy_list = payload["agy_sessions"]
    lines = [
        f"# agy 会话摘要（{meta['since']} – {meta['until']}）",
        "",
        f"- **agy 会话**：{len(agy_list)} 条",
        "",
        *render_agy_table(agy_list),
    ]
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读解析 agy SQLite (.db) 会话（list / show <id>）")
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="按时间窗列出 agy 会话摘要")
    common.add_list_time_args(p_list)
    common.add_common_output_args(p_list)

    p_show = sub.add_parser("show", help="按 agy cascade ID（支持前缀）还原单会话详情")
    common.add_show_args(p_show, "agy cascade ID（支持前缀）")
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
            session = resolve_and_load_agy_session(query, tz, window)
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
        "agy_sessions": collect_agy_sessions(since, until, tz),
    }
    text = (
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_agy_list_markdown(payload)
    )
    common.write_output(text, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
