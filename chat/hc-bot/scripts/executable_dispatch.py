#!/usr/bin/env -S uv run --no-project --script
# /// script
# dependencies = ["PyYAML"]
# ///
"""Preview memory, start or rebootstrap a local hc role, or recover an unsent message."""

import argparse
import datetime
from hashlib import sha256
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

if __name__ == '__main__' and importlib.util.find_spec('yaml') is None:
    os.execvp('uv', ['uv', 'run', '--no-project', '--script', *sys.argv])

from memory_brief import brief, with_memory
from memory_markdown import Memory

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
    task = sys.stdin.buffer.read().decode('utf-8')
    if not task.strip():
        sys.exit('Provide a nonempty task on stdin')
    if args.command == 'rebootstrap':
        current = hc('get', args.terminal)
        if (current.get('address') != args.terminal or current.get('parent') != parent
                or current.get('state') != 'live' or (current.get('status') or {}).get('state') != 'idle'):
            sys.exit('Expected an idle local terminal of the current parent')
        role = current.get('template')
    else:
        if not args.cwd.is_absolute():
            sys.exit('Expected an absolute cwd')
        role = args.role
    if not re.fullmatch('[a-z0-9_-]+', role or ''):
        sys.exit('Expected a local role name')
    commands = {t["name"]: t["command"] for t in hc("templates").get("templates", [])}
    if role not in commands:
        sys.exit("Role not listed by hc templates")
    command = commands[role]
    argv = shlex.split(command)
    model = argv[argv.index("--model") + 1]
    template = Path.home() / ".config/herdr-core/templates" / f"{role}.md"
    header, _, guide = template.read_text().partition("\n---\n")
    if (
        f"name: {role}" not in header.splitlines()
        or f"command: {command}" not in header.splitlines()
        or not guide.strip()
    ):
        sys.exit("Cannot match local role template to hc templates")

    memory = Memory()
    mapping = brief(memory)
    task = with_memory(task, mapping)
    message = guide.strip() + "\n\n" + task
    meta = {"parent": parent, "role": role, "model": model}
    if args.command == 'rebootstrap':
        receipt = hc('send', '--if', 'idle', args.terminal, message)
        state = 'sent' if type(receipt.get('turn')) is int else 'unknown'
        return report(dict(meta, terminal=args.terminal), state, receipt)
    options = ["--bg", "--name", args.name, "--cwd", args.cwd]
    if parent is None:
        options.append("--no-parent")
    result = hc("run", *options, "--", role, task)
    if not result.get("address"):
        sys.exit("Launch unknown; inspect hc ls/get/read before taking further action")
    address = terminal(result["address"])
    meta['terminal'] = address
    receipt = result.get("first_message")
    if not isinstance(receipt, dict):
        return report(meta, "unknown", {})
    if receipt.get("sent") is True:
        return report(meta, "sent", receipt)
    if (
        receipt.get("sent") is not False
        or result.get("parent") != parent
        or result.get("template") != role
    ):
        return report(meta, "unknown", receipt)
    PENDING.mkdir(mode=0o700, exist_ok=True)
    with (PENDING / address).open("x") as file:
        json.dump(
            {
                "meta": meta,
                "created_ms": result["created_ms"],
                "message": message,
                "map_sha256": sha256(mapping.encode()).hexdigest(),
                "withdrawals": memory.withdrawals,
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

    memory = Memory()
    if (memory.paused or memory.withdrawals != packet.get('withdrawals')
            or sha256(brief(memory).encode()).hexdigest() != packet.get('map_sha256')):
        pending.rename(pending.with_suffix('.stopped'))
        sys.exit('停用旧包：记忆地图或撤回范围已变或无法核实。核清后按新任务派发。')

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
    reset = commands.add_parser('rebootstrap', allow_abbrev=False, help='send role guide and task after /new')
    reset.add_argument('terminal', type=terminal)
    reset.add_argument('--confirmed-new', action='store_true', required=True,
                       help='only after confirming /new has completed and the session is empty')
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
        print(brief(Memory()))
        return 0
    parent = os.environ.get("HC_TERMINAL_ID")
    if parent is not None:
        terminal(parent)
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    if args.command == 'recover':
        return recover(args.terminal, parent)
    return run(args, parent)


if __name__ == "__main__":
    sys.exit(main())
