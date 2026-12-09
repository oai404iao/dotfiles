#!/usr/bin/env python3
"""Aggregate Pi, agy, and herdr-core sessions into a unified role-aware view."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common
import agy_history
import pi_history

HERDR_DIR = Path.home() / ".local/state/herdr-core/default"
SESSION_INDEX_PATH = Path.home() / ".local/state/hc-bot/session-index.jsonl"


def load_session_index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    if not SESSION_INDEX_PATH.exists():
        return index
    for line in SESSION_INDEX_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        sid = str(rec.get("session_id") or "").strip()
        if sid:
            index[sid] = rec
    return index


def _resolve_role(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "direct"
    role = str(meta.get("role") or "").strip()
    if role:
        return role
    if meta.get("terminal") and not meta.get("parent"):
        return "router"
    return "hc-unassigned"


def normalize_session(raw: dict[str, Any], index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    harness = str(raw.get("source") or "")
    sid = str(raw.get("id") or raw.get("cascade_id") or "")
    meta = index.get(sid)
    role = _resolve_role(meta)

    if harness == "pi":
        user_turns = int(raw.get("user_turns") or 0)
        tool_counts = raw.get("tool_calls") or {}
        total_tools = sum(tool_counts.values()) if isinstance(tool_counts, dict) else 0
        errors = int(raw.get("error_tool_results") or 0) + int(raw.get("error_stops") or 0)
        excerpts = list(raw.get("user_excerpts") or [])
        error_samples: list[str] = []
    else:
        user_turns = int(raw.get("user_steps") or 0)
        total_tools = int(raw.get("total_tool_calls") or 0)
        errors = int(raw.get("error_steps") or 0)
        excerpts = []
        error_samples = list(raw.get("step_error_samples") or [])

    return {
        "id": sid,
        "short_id": sid[:8],
        "harness": harness,
        "role": role,
        "hc_terminal": str((meta or {}).get("terminal") or ""),
        "hc_name": str((meta or {}).get("name") or ""),
        "hc_parent": str((meta or {}).get("parent") or ""),
        "model": str(raw.get("model") or ""),
        "cwd": str(raw.get("cwd") or ""),
        "first_ts": str(raw.get("first_ts") or ""),
        "last_ts": str(raw.get("last_ts") or ""),
        "duration_s": raw.get("duration_s"),
        "user_turns": user_turns,
        "total_tools": total_tools,
        "errors": errors,
        "multi_turn": user_turns > 1,
        "user_excerpts": excerpts,
        "error_samples": error_samples,
    }


def is_empty_probe(session: dict[str, Any]) -> bool:
    dur = session.get("duration_s")
    return (dur is None or dur == 0) and session["total_tools"] == 0 and session["errors"] == 0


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

    return {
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
                "created_at": common.fmt_dt(created_ts),
                "finished_at": common.fmt_dt(finished_ts),
                "duration_s": round(dur, 1) if dur is not None else None,
                "snap_bytes": snap_bytes,
            }
        )

    results.sort(key=lambda r: r["created_at"])
    return results


def resolve_session(query: str, source: str, tz: dt.tzinfo, include_subagents: bool) -> dict[str, Any]:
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

    src, _, path = candidates[0]
    session = (
        pi_history.parse_pi_file(path, tz, collect_events=True)
        if src == "pi"
        else agy_history.parse_agy_db(path, tz, collect_events=True)
    )
    if session is None:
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
        f"**报错**：{summary['total_errors']} | **多轮纠偏**：{summary['total_multi_turn']} | "
        f"**总耗时**：{common.fmt_duration(summary['total_duration_s'])}",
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

    lines.extend(["", "## 3. Signals 与异常/未关联终端", ""])
    multi_turn = [s for s in sessions if s["multi_turn"] and s["user_excerpts"]]
    err_sessions = [s for s in sessions if s["errors"] > 0]
    if not (multi_turn or err_sessions or herdr_attn):
        lines.append("无异常信号或未关联终端。")
        return "\n".join(lines) + "\n"

    if multi_turn:
        lines.append("**多轮用户纠偏 / 追问（`user_turns > 1`）**：")
        for s in multi_turn:
            followups = s["user_excerpts"][1:] if len(s["user_excerpts"]) > 1 else s["user_excerpts"]
            lines.append(f"- `{s['role']}`/`{s['short_id']}` (`{s['cwd']}`): {' | '.join(followups)}")
        lines.append("")

    if err_sessions:
        lines.append("**会话报错样本**：")
        for s in err_sessions:
            samples = "; ".join(s["error_samples"]) if s["error_samples"] else "-"
            lines.append(f"- `{s['role']}`/`{s['harness']}` `{s['short_id']}` (`{s['cwd'] or '-'}`): errors={s['errors']}, samples={samples}")
        lines.append("")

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
    p_list.add_argument("--role", help="按角色过滤（如 reviewer、builder、router、direct）")
    p_list.add_argument("--include-subagents", action="store_true", help="包含 Pi subagent 会话")
    p_list.add_argument("--include-empty", action="store_true", help="包含 0s 且无工具调用的空探针会话")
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
        try:
            session = resolve_session(query, args.source, tz, args.include_subagents)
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
    index = load_session_index()
    raw_sessions: list[dict[str, Any]] = []
    if src in ("all", "pi"):
        raw_sessions.extend(pi_history.collect_pi_sessions(since, until, tz, args.include_subagents))
    if src in ("all", "agy"):
        raw_sessions.extend(agy_history.collect_agy_sessions(since, until, tz))

    sessions = [normalize_session(r, index) for r in raw_sessions]
    filtered_empty = 0
    if not args.include_empty:
        kept = [s for s in sessions if not is_empty_probe(s)]
        filtered_empty = len(sessions) - len(kept)
        sessions = kept

    herdr_terminals = collect_herdr_terminals(since, until, tz) if src in ("all", "herdr") else []
    role_filter = args.role.strip() if args.role else None
    if role_filter:
        sessions = [s for s in sessions if s["role"] == role_filter]
        herdr_terminals = [] if role_filter == "direct" else [t for t in herdr_terminals if t.get("template") == role_filter]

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
            "since": common.fmt_dt(since),
            "until": common.fmt_dt(until),
            "source": src,
            "role": role_filter,
            "filtered_empty": filtered_empty,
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
