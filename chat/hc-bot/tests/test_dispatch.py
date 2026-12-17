import datetime
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/dispatch.py"
TASK = '--force $(touch INJECTED) `pwd` $HOME\n"原文"\n'
GUIDE = "Your bot home is `/bots/builder`.\nRead SOUL.md MEMORY.md protocol.md"
RUN = ("run", "--name", "job", "--cwd", "/work", "builder")
RECOVER = ("recover", "t7", "--confirmed-unsent")
TERM = {
    "address": "t7",
    "parent": "t1",
    "created_ms": 123,
    "template": "builder",
    "state": "live",
    "status": {"state": "idle"},
    "turn": 0,
    "first_message": {"sent": False},
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HC_TERMINAL_ID", "t1")
    monkeypatch.setenv("PATH", str(tmp_path))
    cli = Path("hc")
    cli.write_text(
        f"#!{sys.executable}\n"
        + """import json, sys
from pathlib import Path
with open('calls', 'a') as log:
    print(json.dumps(sys.argv[1:]), file=log)
print(Path(sys.argv[1]).read_text())
"""
    )
    cli.chmod(0o700)
    command = "pi --model openai/test --thinking medium"
    Path("templates").write_text(
        json.dumps({"templates": [{"name": "builder", "command": command}]})
    )
    template = Path(".config/herdr-core/templates/builder.md")
    template.parent.mkdir(parents=True)
    template.write_text(f"---\nname: builder\ncommand: {command}\n---\n\n{GUIDE}\n")
    Path("run").write_text(json.dumps(TERM))
    Path("get").write_text(json.dumps(TERM))
    Path("send").write_text('{"turn":0,"started":false}')
    return template


def invoke(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        check=False,
        input=TASK,
        text=True,
        capture_output=True,
    )


def calls():
    return [json.loads(line) for line in Path("calls").read_text().splitlines()]


def records():
    return [
        json.loads(line)
        for line in Path(".local/state/hc-bot/dispatch-index.jsonl")
        .read_text()
        .splitlines()
    ]


def test_replay_original_once(home):
    assert "unsent" in invoke(*RUN).stdout
    assert calls()[-1][-2:] == ["builder", TASK]
    packet = Path(".local/state/hc-bot/dispatch-pending/t7")
    assert packet.stat().st_mode & 0o777 == 0o600
    home.unlink()
    assert invoke(*RECOVER[:2]).returncode != 0
    result = invoke(*RECOVER)
    assert json.loads(result.stdout)["first_message"] == "recovered"
    assert json.loads(result.stdout)["started"] is False
    assert not packet.exists()
    assert invoke(*RECOVER).returncode != 0
    assert [c for c in calls() if c[0] == "send"] == [
        ["send", "--json", "--if", "idle", "t7", GUIDE + "\n\n" + TASK]
    ]
    assert not Path("INJECTED").exists()
    rows = records()
    assert [r["first_message"] for r in rows] == ["unsent", "recovered"]
    for row in rows:
        assert datetime.datetime.fromisoformat(row.pop("ts")).tzinfo
        row.pop("first_message")
        assert row == {
            "terminal": "t7",
            "parent": "t1",
            "role": "builder",
            "model": "openai/test",
        }


@pytest.mark.parametrize(
    "receipt,state", [({"sent": True, "started": False}, "sent"), (None, "unknown")]
)
def test_no_replay_without_explicit_failure(home, receipt, state):
    Path("run").write_text(json.dumps(dict(TERM, first_message=receipt)))
    row = json.loads(invoke(*RUN).stdout)
    assert row["first_message"] == state
    assert row["started"] is (receipt or {}).get("started")
    assert invoke(*RECOVER).returncode != 0
    assert not any(c[0] == "send" for c in calls())


def test_blocked_then_ambiguous_send(home):
    invoke(*RUN)
    Path("get").write_text(json.dumps(dict(TERM, status={"state": "blocked"})))
    assert invoke(*RECOVER).returncode != 0
    assert not any(c[0] == "send" for c in calls())
    Path("get").write_text(json.dumps(TERM))
    Path("send").write_text("invalid")
    assert "unknown" in invoke(*RECOVER).stdout
    assert invoke(*RECOVER).returncode != 0
    assert sum(c[0] == "send" for c in calls()) == 1
    assert records()[-1]["first_message"] == "unknown"


def test_parentless_run_and_single_recovery(home, monkeypatch):
    monkeypatch.delenv("HC_TERMINAL_ID")
    no_parent = json.dumps(dict(TERM, parent=None))
    Path("run").write_text(no_parent)
    result = invoke(*RUN)
    assert "unsent" in result.stdout
    assert "--no-parent" in calls()[-1] and "--parent" not in calls()[-1]
    assert json.loads(result.stdout)["terminal"] == "t7"
    assert invoke(*RECOVER).returncode != 0  # get still reports t1
    Path("get").write_text(no_parent)
    assert invoke(*RECOVER).returncode == 0
    assert invoke(*RECOVER).returncode != 0
    assert [c[-1] for c in calls() if c[0] == "send"] == [GUIDE + "\n\n" + TASK]
    assert [row["parent"] for row in records()] == [None, None]


def test_parentless_caller_cannot_take_over(home, monkeypatch):
    assert "unsent" in invoke(*RUN).stdout
    monkeypatch.delenv("HC_TERMINAL_ID")
    Path("get").write_text(json.dumps(dict(TERM, parent=None)))
    assert invoke(*RECOVER).returncode != 0
    assert not any(c[0] == "send" for c in calls())
