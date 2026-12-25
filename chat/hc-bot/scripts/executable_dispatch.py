#!/usr/bin/env python3
"""Preview memory, launch a local hc role, or recover an explicitly unsent message."""

import argparse
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from memory_brief import brief, with_memory

STATE = Path.home() / ".local/state/hc-bot"
PENDING = STATE / "dispatch-pending"


def hc(command, *args):
    result = subprocess.run(
        ["hc", command, "--json", *args], check=False, stdout=subprocess.PIPE
    )
    try:
        data = json.loads(result.stdout)
    except ValueError:
        data = None
    return data if result.returncode == 0 and isinstance(data, dict) else {}


def terminal(value):
    if not re.fullmatch("t[a-z0-9]+", value or ""):
        sys.exit("Expected a local hc terminal ID")
    return value


def report(meta, state, receipt):
    row = dict(
        meta,
        ts=datetime.datetime.now(datetime.UTC).isoformat(),
        first_message=state,
    )
    print(
        json.dumps(
            dict(row, started=receipt.get("started"), reason=receipt.get("reason"))
        ),
        flush=True,
    )
    with (STATE / "dispatch-index.jsonl").open("a") as index:
        index.write(json.dumps(row) + "\n")
    return 0 if state in ("sent", "recovered") else 1


def run(args, parent):
    task = sys.stdin.read()
    if (
        not task.strip()
        or not args.cwd.is_absolute()
        or not re.fullmatch("[a-z0-9_-]+", args.role)
    ):
        sys.exit("Provide a nonempty task on stdin, absolute cwd and local role name")
    commands = {t["name"]: t["command"] for t in hc("templates").get("templates", [])}
    if args.role not in commands:
        sys.exit("Role not listed by hc templates")
    command = commands[args.role]
    argv = shlex.split(command)
    model = argv[argv.index("--model") + 1]
    template = Path.home() / ".config/herdr-core/templates" / f"{args.role}.md"
    header, _, guide = template.read_text().partition("\n---\n")
    if (
        f"name: {args.role}" not in header.splitlines()
        or f"command: {command}" not in header.splitlines()
        or not guide.strip()
    ):
        sys.exit("Cannot match local role template to hc templates")

    task = with_memory(args.role, args.cwd, task)
    options = ["--bg", "--name", args.name, "--cwd", args.cwd]
    if parent is None:
        options.append("--no-parent")
    result = hc("run", *options, "--", args.role, task)
    if not result.get("address"):
        sys.exit("Launch unknown; inspect hc ls/get/read before taking further action")
    address = terminal(result["address"])
    meta = {"terminal": address, "parent": parent, "role": args.role, "model": model}
    receipt = result.get("first_message")
    if not isinstance(receipt, dict):
        return report(meta, "unknown", {})
    if receipt.get("sent") is True:
        return report(meta, "sent", receipt)
    if (
        receipt.get("sent") is not False
        or result.get("parent") != parent
        or result.get("template") != args.role
    ):
        return report(meta, "unknown", receipt)
    PENDING.mkdir(mode=0o700, exist_ok=True)
    with (PENDING / address).open("x") as file:
        json.dump(
            {
                "meta": meta,
                "created_ms": result["created_ms"],
                "message": guide.strip() + "\n\n" + task,
            },
            file,
        )
    return report(meta, "unsent", receipt)


def recover(address, parent):
    pending = PENDING / address
    if not pending.exists():
        sys.exit("No unsent packet; do not resend")
    packet = json.loads(pending.read_text())
    meta = packet["meta"]
    current = hc("get", address)
    if (
        meta["parent"] != parent
        or current.get("parent") != parent
        or current.get("address") != address
        or current.get("template") != meta["role"]
        or current.get("created_ms") != packet["created_ms"]
        or current.get("state") != "live"
        or (current.get("status") or {}).get("state") != "idle"
        or current.get("turn") != 0
        or (current.get("first_message") or {}).get("sent") is not False
    ):
        sys.exit("Not the original idle, unsent terminal; inspect hc get/read")

    # Claim before sending: a crash or ambiguous receipt must not enable a second paste.
    claimed = pending.rename(pending.with_suffix(".attempted"))
    receipt = hc("send", "--if", "idle", address, packet["message"])
    if type(receipt.get("turn")) is not int:
        return report(meta, "unknown", receipt)
    claimed.unlink()
    return report(meta, "recovered", receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(required=True, dest="command")
    preview = commands.add_parser("brief", help="show memory without launching a terminal")
    preview.add_argument("--role", default="router")
    preview.add_argument("--cwd", type=Path, default=Path.cwd())
    preview.add_argument("topics", nargs="*")
    launch = commands.add_parser("run", help="read the complete task from stdin")
    launch.add_argument("--cwd", required=True, type=Path)
    launch.add_argument("--name", required=True)
    launch.add_argument("role")
    replay = commands.add_parser("recover", allow_abbrev=False)
    replay.add_argument("terminal", type=terminal)
    replay.add_argument(
        "--confirmed-unsent",
        action="store_true",
        required=True,
        help="after authorized unlock and hc get/read confirm no delivery",
    )
    args = parser.parse_args()
    if args.command == "brief":
        if not re.fullmatch("[a-z0-9_-]+", args.role):
            parser.error("expected a local role name")
        print(brief(args.role, args.cwd, " ".join(args.topics)))
        return 0
    parent = os.environ.get("HC_TERMINAL_ID")
    if parent is not None:
        terminal(parent)
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    return (
        run(args, parent) if args.command == "run" else recover(args.terminal, parent)
    )


if __name__ == "__main__":
    sys.exit(main())
