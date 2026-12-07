#!/usr/bin/env python3
"""Aggregate Pi, agy, and herdr-core session summaries & details (read-only, stdlib only)."""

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
        app = status_obj.get("app") if isinstance(status_obj, dict) else None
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
                "app": app,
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
        for sid, path in pi_history.find_pi_candidates(query, include_subagents):
            candidates.append(("pi", sid, path))
    if source in ("all", "agy"):
        for cid, db_path in agy_history.find_agy_candidates(query):
            candidates.append(("agy", cid, db_path))

    exact = [c for c in candidates if c[1] == query or c[2].stem == query]
    if len(exact) == 1:
        candidates = exact

    if not candidates:
        raise ValueError(f"未找到匹配 ID '{query}' 的会话（source={source}）")
    if len(candidates) > 1:
        preview = ", ".join(f"{src}:{sid[:16]}" for src, sid, _ in candidates[:8])
        raise ValueError(f"ID 前缀 '{query}' 匹配到 {len(candidates)} 个会话，请提供更长前缀：{preview}")

    src, _, target = candidates[0]
    session = (
        pi_history.parse_pi_file(target, tz, collect_events=True)
        if src == "pi"
        else agy_history.parse_agy_db(target, tz, collect_events=True)
    )
    if session is None:
        raise ValueError(f"无法读取会话文件：{target}")
    session.pop("_first_dt", None)
    session.pop("_last_dt", None)
    return session


def render_list_markdown(payload: dict[str, Any]) -> str:
    meta = payload["window"]
    source = meta["source"]
    pi_list = payload.get("pi_sessions", [])
    agy_list = payload.get("agy_sessions", [])
    herdr_list = payload.get("herdr_terminals", [])
    abnormal = [t for t in herdr_list if (t["exit_code"] not in (None, 0)) or t["signal"] is not None]

    lines: list[str] = [
        f"# 会话采集摘要（{meta['since']} – {meta['until']}，source={source}）",
        "",
    ]
    if source in ("all", "pi"):
        lines.append(f"- **Pi 会话**：{len(pi_list)} 条")
    if source in ("all", "agy"):
        lines.append(f"- **agy 会话**：{len(agy_list)} 条")
    if source in ("all", "herdr"):
        lines.append(f"- **herdr-core 终端**：{len(herdr_list)} 个（异常退出 {len(abnormal)} 个）")

    if source in ("all", "pi"):
        lines.extend(["", "## 1. Pi 会话", "", *pi_history.render_pi_table(pi_list)])

    if source in ("all", "agy"):
        lines.extend(["", "## 2. agy 会话", "", *agy_history.render_agy_table(agy_list)])

    if source in ("all", "herdr"):
        lines.extend(["", "## 3. herdr-core 终端与异常退出", ""])
        if not herdr_list:
            lines.append("无匹配终端。")
        else:
            if abnormal:
                lines.append("**异常退出终端**：")
                for t in abnormal:
                    lines.append(
                        f"- `{t['address']}` (`{t['name']}`, template=`{t['template'] or '-'}`, parent=`{t['parent'] or '-'}`): "
                        f"exit={t['exit_code']} signal={t['signal']} reason={t['reason'] or '-'}"
                    )
                lines.append("")
            lines.extend(
                [
                    "| 地址 | 名称 | 模板 | 父终端 | 状态 / Exit | 耗时 | 快照大小 | 工作目录 |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |",
                ]
            )
            for t in herdr_list:
                st_str = t["state"]
                if t["exit_code"] is not None:
                    st_str += f" ({t['exit_code']})"
                elif t["run_state"]:
                    st_str += f" ({t['run_state']})"
                dur = common.fmt_duration(t["duration_s"])
                snap = f"{t['snap_bytes']} B" if t["snap_bytes"] else "-"
                lines.append(
                    f"| `{t['address']}` | `{t['name']}` | `{t['template'] or '-'}` | `{t['parent'] or '-'}` | `{st_str}` | {dur} | {snap} | `{t['cwd']}` |"
                )

    lines.extend(["", "## 4. 偏好纠偏与 Bad-Case 信号（Signals）", ""])
    multi_turn_pi = [p for p in pi_list if p["user_turns"] > 1 and p["user_excerpts"]]
    pi_errors = [p for p in pi_list if p["error_tool_results"] > 0 or p["error_stops"] > 0]
    agy_errors = [a for a in agy_list if a["error_steps"] > 0 or a["step_error_samples"]]

    if not (multi_turn_pi or pi_errors or agy_errors or abnormal):
        lines.append("未检测到多轮纠偏或异常错误信号。")
    else:
        if multi_turn_pi:
            lines.append("**多轮用户纠偏 / 追问候选（Pi `user_turns > 1`）**：")
            for p in multi_turn_pi:
                followups = p["user_excerpts"][1:] if len(p["user_excerpts"]) > 1 else p["user_excerpts"]
                joined = " | ".join(followups)
                lines.append(f"- `{p['id'][:8]}` (`{p['cwd']}`, {p['user_turns']} turns): {joined}")
            lines.append("")
        if pi_errors or agy_errors or abnormal:
            lines.append("**工具报错 / 异常终止样本（Bad-Case 候选）**：")
            for p in pi_errors:
                lines.append(
                    f"- Pi `{p['id'][:8]}` (`{p['cwd']}`): tool_errors={p['error_tool_results']}, error_stops={p['error_stops']}"
                )
            for a in agy_errors:
                samples = "; ".join(a["step_error_samples"]) if a["step_error_samples"] else "-"
                lines.append(
                    f"- agy `{a['cascade_id'][:8]}` (`{a['cwd'] or '-'}`): error_steps={a['error_steps']}, samples={samples}"
                )
            for t in abnormal:
                lines.append(
                    f"- herdr `{t['address']}` (`{t['name']}`, template=`{t['template'] or '-'}`): "
                    f"exit={t['exit_code']} signal={t['signal']} (check via `hc read {t['address']}`)"
                )

    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读采集与汇总 Pi / agy / herdr-core 会话（list / show <id>）"
    )
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="按时间窗汇总 Pi / agy / herdr-core 会话")
    common.add_list_time_args(p_list)
    p_list.add_argument("--source", choices=["pi", "agy", "herdr", "all"], default="all", help="数据源过滤（默认 all）")
    p_list.add_argument("--include-subagents", action="store_true", help="包含 Pi subagent 会话")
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
    payload: dict[str, Any] = {
        "window": {"since": common.fmt_dt(since), "until": common.fmt_dt(until), "source": src},
        "pi_sessions": pi_history.collect_pi_sessions(since, until, tz, args.include_subagents)
        if src in ("all", "pi")
        else [],
        "agy_sessions": agy_history.collect_agy_sessions(since, until, tz) if src in ("all", "agy") else [],
        "herdr_terminals": collect_herdr_terminals(since, until, tz) if src in ("all", "herdr") else [],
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
