#!/usr/bin/env python3
"""Record hc terminal <-> harness session mapping into ~/.local/state/hc-bot/session-index.jsonl."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

INDEX_PATH = Path.home() / ".local/state/hc-bot/session-index.jsonl"


def _open_private(path: str, flags: int) -> int:
    return os.open(path, flags | os.O_NOFOLLOW, 0o600)


def _query_hc_terminal(terminal_id: str) -> dict:
    try:
        proc = subprocess.run(
            ["hc", "get", terminal_id, "--json"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout)
    except Exception:
        pass
    return {}


def main() -> int:
    terminal_id = os.environ.get("HC_TERMINAL_ID", "").strip()
    if not terminal_id:
        return 0

    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return 0

    session_id = str(payload.get("conversationId") or payload.get("sessionId") or "").strip()
    if not session_id:
        return 0

    term = _query_hc_terminal(terminal_id)
    workspace_paths = payload.get("workspacePaths") or []
    cwd = str(term.get("cwd") or (workspace_paths[0] if workspace_paths else "") or os.getcwd())
    record = {
        "ts": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
        "terminal": terminal_id,
        "role": term.get("template") or "",
        "name": term.get("name") or "",
        "parent": term.get("parent") or "",
        "harness": "agy",
        "cwd": cwd,
        "session_id": session_id,
        "model": str(payload.get("modelName") or ""),
    }

    INDEX_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    INDEX_PATH.parent.chmod(0o700, follow_symlinks=False)
    with open(INDEX_PATH, "a", encoding="utf-8", opener=_open_private) as fh:
        os.fchmod(fh.fileno(), 0o600)
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
