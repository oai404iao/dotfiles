#!/usr/bin/env python3
"""Aggregate Pi, agy, and herdr-core sessions into a unified role-aware view."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common
import agy_history
import pi_history

HERDR_DIR = Path.home() / ".local/state/herdr-core/default"
SESSION_INDEX_PATH = Path.home() / ".local/state/hc-bot/session-index.jsonl"


def read_index(path: Path, key: str, until: dt.datetime) -> dict[str, dict[str, Any]]:
    index = {}
    if not path.is_file():
        return index
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict) or not rec.get(key):
            continue
        ts = common.parse_iso_ts(rec.get("ts"), until.tzinfo)
        if ts and ts >= until:
            continue
        index[rec[key]] = rec
    return index


def link_sessions(
    rows: list[dict[str, Any]], until: dt.datetime, terminals: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    index = read_index(SESSION_INDEX_PATH, "session_id", until)
    dispatch = read_index(SESSION_INDEX_PATH.with_name("dispatch-index.jsonl"), "terminal", until)
    launches = {
        t["address"]: dict(parent=t["parent"], role=t["template"], created_at=t["created_at"])
        for t in terminals if t["address"]
    }
    for terminal, record in dispatch.items():
        launches.setdefault(terminal, {}).update(record)
    used = {m.get("terminal") for m in index.values()}
    candidates = defaultdict(list)
    received = defaultdict(set)
    for row in rows:
        if row["is_subagent"]:
            continue
        for sender, tags in row["receipts"].items():
            received[sender].update(tags)
        hint = row["assignment"]
        if row["source"] != "agy" or row["id"] in index or not hint.get("parent") or not hint["ts"]:
            continue
        matches = []
        start = dt.datetime.fromisoformat(hint["ts"])
        for terminal, launch in launches.items():
            if terminal in used or launch.get("parent") != hint["parent"]:
                continue
            if hint["role"] and launch.get("role") != hint["role"]:
                continue
            created = common.parse_iso_ts(launch.get("created_at"), until.tzinfo)
            if created and created > start:
                continue
            receipt = common.parse_iso_ts(launch.get("ts"), until.tzinfo)
            if any(ts and abs((ts - start).total_seconds()) <= 60 for ts in (created, receipt)):
                matches.append(terminal)
        if len(matches) == 1:
            candidates[matches[0]].append(row["id"])
    for terminal, ids in candidates.items():
        if len(ids) == 1:
            index[ids[0]] = {"terminal": terminal, "inferred": True}

    sessions = []
    for row in rows:
        meta = {} if row["is_subagent"] else index.get(row["id"], {})
        terminal = meta.get("terminal", "")
        sessions.append(normalize_session(row, meta, launches.get(terminal, {}), sorted(received[terminal])))
    return sessions


def normalize_session(
    raw: dict[str, Any], meta: dict[str, Any], launch: dict[str, Any], receipts: list[str],
) -> dict[str, Any]:
    harness = raw["source"]
    sid = raw["id"]
    hint = raw["assignment"]
    parent = meta.get("parent") or launch.get("parent") or hint.get("parent") or ""
    role = meta.get("role") or launch.get("role") or hint.get("role")
    if raw["is_subagent"]:
        role = "internal"
    elif not role:
        role = "hc-unassigned" if parent else "router" if meta.get("terminal") else "unknown"

    if harness == "pi":
        user_turns = int(raw.get("user_turns") or 0)
        tool_counts = raw.get("tool_calls") or {}
        total_tools = sum(tool_counts.values()) if isinstance(tool_counts, dict) else 0
        errors = int(raw.get("error_tool_results") or 0) + int(raw.get("error_stops") or 0)
    else:
        user_turns = int(raw.get("user_steps") or 0)
        total_tools = int(raw.get("total_tool_calls") or 0)
        errors = int(raw.get("error_steps") or 0)

    return {
        "id": sid,
        "short_id": sid[:8],
        "harness": harness,
        "role": role,
        "hc_terminal": meta.get("terminal", ""),
        "hc_parent": "" if raw["is_subagent"] else parent,
        "terminal_inferred": bool(meta.get("inferred")),
        "is_subagent": raw["is_subagent"],
        "parent_session": raw.get("parent_session", ""),
        "purpose": hint.get("purpose", "unknown") if role == "reviewer" else None,
        "received_statuses": receipts,
        "lesson_refs": raw["lesson_refs"],
        "delivery_refs": raw["delivery_refs"],
        "answer_refs": raw.get("answer_refs", []),
        "launch_model": launch.get("model") or meta.get("model") or "",
        "first_message": launch.get("first_message") or "unknown",
        "model_switched": "," in raw["model"],
        "assistant_turns": raw.get("assistant_turns", raw.get("assistant_steps", 0)),
        "model": str(raw.get("model") or ""),
        "cwd": str(raw.get("cwd") or ""),
        "first_ts": str(raw.get("first_ts") or ""),
        "last_ts": str(raw.get("last_ts") or ""),
        "duration_s": raw.get("duration_s"),
        "user_turns": user_turns,
        "total_tools": total_tools,
        "tool_results": raw.get("tool_results", raw.get("tool_steps", 0)),
        "errors": errors,
        "multi_turn": user_turns > 1,
    }


def is_empty_probe(session: dict[str, Any]) -> bool:
    return not any(session[k] for k in ("user_turns", "assistant_turns", "total_tools", "tool_results", "errors"))


def build_summary(sessions: list[dict[str, Any]]) -> dict[str, Any]:
    by_role: dict[str, dict[str, Any]] = {}
    total_errors = 0
    total_multi_turn = 0
    total_duration = 0.0

    for s in sessions:
        role = s["role"]
        bucket = by_role.setdefault(
            role,
            {"sessions": 0, "errors": 0, "multi_turn": 0, "duration_s": 0.0, "harnesses": []},
        )
        bucket["sessions"] += 1
        bucket["errors"] += s["errors"]
        bucket["multi_turn"] += 1 if s["multi_turn"] else 0
        dur = float(s["duration_s"] or 0.0)
        bucket["duration_s"] = round(bucket["duration_s"] + dur, 1)
        if s["harness"] and s["harness"] not in bucket["harnesses"]:
            bucket["harnesses"].append(s["harness"])

        total_errors += s["errors"]
        total_multi_turn += 1 if s["multi_turn"] else 0
        total_duration += dur

    reviews = {}
    seen = set()
    for s in sessions:
        if s["role"] != "reviewer":
            continue
        terminal = s["hc_terminal"]
        if terminal and terminal in seen:
            continue
        stats = reviews.setdefault(s["purpose"], {
            "terminals": 0, "unlinked_sessions": 0, "receipts": Counter(), "unmatched": 0, "both": 0,
        })
        if not terminal:
            stats["unlinked_sessions"] += 1
            continue
        seen.add(terminal)
        stats["terminals"] += 1
        tags = s["received_statuses"]
        stats["receipts"].update(tags)
        stats["unmatched"] += not tags
        stats["both"] += {"CHANGES_REQUESTED", "APPROVED_CLEANED"}.issubset(tags)

    return {
        "reviews": reviews,
        "total_sessions": len(sessions),
        "total_errors": total_errors,
        "total_multi_turn": total_multi_turn,
        "total_duration_s": round(total_duration, 1),
        "by_role": by_role,
    }


def collect_herdr_terminals(since: dt.datetime, until: dt.datetime, tz: dt.tzinfo) -> list[dict[str, Any]]:
    tj_path = HERDR_DIR / "terminals.json"
    if not tj_path.is_file():
        return []
    try:
        data = json.loads(tj_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    raw_terms = data.get("terminals")
    if not isinstance(raw_terms, dict):
        return []

    screens_dir = HERDR_DIR / "screens"
    results: list[dict[str, Any]] = []
    now = dt.datetime.now(tz=tz)

    for term in raw_terms.values():
        if not isinstance(term, dict):
            continue
        created_ts = common.parse_iso_ts(term.get("created_ms"), tz)
        finished_ts = common.parse_iso_ts(term.get("finished_ms"), tz)
        effective_end = finished_ts or now
        if not common.overlaps(created_ts, effective_end, since, until):
            continue

        addr = term.get("address") or ""
        snap_path = screens_dir / f"{addr}.snap" if addr else None
        snap_bytes = snap_path.stat().st_size if snap_path and snap_path.is_file() else 0
        dur = ((finished_ts or now) - created_ts).total_seconds() if created_ts else None

        status_obj = term.get("status")
        run_state = status_obj.get("state") if isinstance(status_obj, dict) else None

        results.append(
            {
                "address": addr,
                "name": term.get("name") or "",
                "template": term.get("template") or "",
                "parent": term.get("parent") or "",
                "cwd": term.get("cwd") or "",
                "state": term.get("state") or "",
                "exit_code": term.get("exit_code"),
                "signal": term.get("signal"),
                "reason": term.get("reason") or "",
                "run_state": run_state,
                "created_at": created_ts.isoformat(sep=" ") if created_ts else "-",
                "finished_at": common.fmt_dt(finished_ts),
                "duration_s": round(dur, 1) if dur is not None else None,
                "snap_bytes": snap_bytes,
            }
        )

    results.sort(key=lambda r: r["created_at"])
    return results


def resolve_session(query: str, source: str, tz: dt.tzinfo, include_subagents: bool, window=None) -> dict[str, Any]:
    candidates: list[tuple[str, str, Path]] = []
    if source in ("all", "pi"):
        candidates.extend(("pi", sid, path) for sid, path in pi_history.find_pi_candidates(query, include_subagents))
    if source in ("all", "agy"):
        candidates.extend(("agy", sid, path) for sid, path in agy_history.find_agy_candidates(query))

    exact = [candidate for candidate in candidates if query in (candidate[1], candidate[2].stem)]
    if len(exact) == 1:
        candidates = exact
    if not candidates:
        raise ValueError(f"未找到前缀为 '{query}' 的会话（source={source}）")
    if len(candidates) > 1:
        ids = ", ".join(f"{src}:{sid[:16]}" for src, sid, _ in candidates[:5])
        raise ValueError(f"前缀 '{query}' 匹配到多个会话（{len(candidates)} 个）：{ids}")

    src, sid, path = candidates[0]
    session = (
        pi_history.parse_pi_file(path, tz, collect_events=True, window=window)
        if src == "pi"
        else agy_history.parse_agy_db(path, tz, collect_events=True, window=window)
    )
    if session is None or (src == 'pi' and session['id'] != sid):
        raise ValueError(f"会话 '{query}' 读取失败")
    session.pop("_first_dt", None)
    session.pop("_last_dt", None)
    return session


def _fmt_time_span(first_ts: str, last_ts: str) -> str:
    start = first_ts[11:16] if len(first_ts) >= 16 else first_ts
    end = last_ts[11:16] if len(last_ts) >= 16 else last_ts
    return f"{start}–{end}" if start and end else (start or end or "-")


def render_list_markdown(payload: dict[str, Any]) -> str:
    meta = payload["window"]
    summary = payload["summary"]
    sessions = payload["sessions"]
    herdr_attn = payload["herdr_attention"]

    lines: list[str] = [
        f"# 会话采集摘要（{meta['since']} – {meta['until']}，source={meta['source']}）",
        "",
        f"- **有效会话**：{summary['total_sessions']} 条（已过滤空探针 {meta['filtered_empty']} 条） | "
        f"**报错**：{summary['total_errors']} | **多轮输入**：{summary['total_multi_turn']} | "
        f"**总耗时**：{common.fmt_duration(summary['total_duration_s'])}",
        f"- 窗内内部子会话：Pi {meta['internal_found'].get('pi', 0)}，agy {meta['internal_found'].get('agy', 0)}。",
        "",
        "## 1. 按角色统计",
        "",
    ]

    by_role = summary["by_role"]
    if not by_role:
        lines.append("无匹配会话。")
    else:
        lines.extend(
            [
                "| 角色 (Role) | Harness | 会话数 | 报错数 | 多轮数 | 总耗时 |",
                "| :--- | :--- | ---: | ---: | ---: | ---: |",
            ]
        )
        for role, stats in sorted(by_role.items(), key=lambda kv: (-kv[1]["sessions"], kv[0])):
            harnesses = ",".join(stats["harnesses"]) or "-"
            lines.append(
                f"| `{role}` | `{harnesses}` | {stats['sessions']} | {stats['errors']} | "
                f"{stats['multi_turn']} | {common.fmt_duration(stats['duration_s'])} |"
            )

    lines.extend(["", "## 2. 统一会话明细", ""])
    if not sessions:
        lines.append("无匹配会话。")
    else:
        lines.extend(
            [
                "| Role | Harness | HC | ID | 起止 | 耗时 | 轮次 | 工具 | 报错 | 工作目录 |",
                "| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
            ]
        )
        for s in sessions:
            lines.append(
                f"| `{s['role']}` | `{s['harness']}` | `{s['hc_terminal'] or '-'}` | `{s['short_id']}` | "
                f"{_fmt_time_span(s['first_ts'], s['last_ts'])} | {common.fmt_duration(s['duration_s'])} | "
                f"{s['user_turns']} | {s['total_tools']} | {s['errors']} | `{s['cwd'] or '-'}` |"
            )

    lines.extend(["", "## 3. Reviewer 接收方回执（按发送终端去重）", ""])
    for purpose, stats in summary["reviews"].items():
        tags = ", ".join(f"{k}={v}" for k, v in stats["receipts"].items())
        lines.append(f"- {purpose}: {stats['terminals']} 个终端，未关联会话 {stats['unlinked_sessions']}，"
                     f"未见回执 {stats['unmatched']}，通过和打回均有 {stats['both']}；{tags or '-'}")

    if herdr_attn:
        lines.append("**异常退出或未关联会话的 `herdr-core` 终端**：")
        for t in herdr_attn:
            lines.append(
                f"- `{t['address']}` (`{t['name'] or '-'}`, role=`{t['template'] or '-'}`, state=`{t['state']}`): "
                f"exit={t['exit_code']} signal={t['signal']} cwd=`{t['cwd']}`"
            )

    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读采集与汇总 Pi / agy / herdr-core 会话（list / show <id>）")
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="按时间窗汇总并按角色统计会话")
    common.add_list_time_args(p_list)
    p_list.add_argument("--source", choices=["pi", "agy", "herdr", "all"], default="all", help="数据源过滤（默认 all）")
    p_list.add_argument("--role", help="按角色过滤（如 reviewer、builder、router、unknown）")
    p_list.add_argument("--include-subagents", action="store_true", help="包含内部子会话")
    p_list.add_argument("--include-empty", action="store_true", help="包含无用户、助手、工具和错误的记录")
    common.add_common_output_args(p_list)

    p_show = sub.add_parser("show", help="按会话 ID（支持前缀）还原单会话详情")
    common.add_show_args(p_show, "Pi session ID 或 agy cascade ID（支持前缀）")
    p_show.add_argument("--source", choices=["pi", "agy", "all"], default="all", help="数据源限定（默认 all）")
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
            session = resolve_session(query, args.source, tz, args.include_subagents, window)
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

    src = args.source
    raw_sessions: list[dict[str, Any]] = []
    if src in ("all", "pi"):
        raw_sessions.extend(pi_history.collect_pi_sessions(since, until, tz, include_subagents=True))
    if src in ("all", "agy"):
        raw_sessions.extend(agy_history.collect_agy_sessions(since, until, tz))

    terminals = collect_herdr_terminals(since, until, tz)
    sessions = link_sessions(raw_sessions, until, terminals)
    internal = Counter(s["harness"] for s in sessions if s["is_subagent"])
    if not args.include_subagents:
        sessions = [s for s in sessions if not s["is_subagent"]]
    filtered_empty = 0
    if not args.include_empty:
        kept = [s for s in sessions if not is_empty_probe(s)]
        filtered_empty = len(sessions) - len(kept)
        sessions = kept

    herdr_terminals = terminals if src in ("all", "herdr") else []
    role_filter = args.role.strip() if args.role else None
    if role_filter:
        sessions = [s for s in sessions if s["role"] == role_filter]
        herdr_terminals = [t for t in herdr_terminals if t.get("template") == role_filter]

    sessions.sort(key=lambda s: s["first_ts"])
    mapped_terminals = {s["hc_terminal"] for s in sessions if s["hc_terminal"]}
    herdr_attention = [
        t
        for t in herdr_terminals
        if (t["exit_code"] not in (None, 0))
        or (t["signal"] is not None)
        or (t["address"] and t["address"] not in mapped_terminals)
    ]

    payload: dict[str, Any] = {
        "window": {
            "since": since.isoformat(sep=" "),
            "until": until.isoformat(sep=" "),
            "source": src,
            "role": role_filter,
            "filtered_empty": filtered_empty,
            "internal_found": internal,
        },
        "summary": build_summary(sessions),
        "sessions": sessions,
        "herdr_attention": herdr_attention,
    }
    text = (
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_list_markdown(payload)
    )
    common.write_output(text, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
