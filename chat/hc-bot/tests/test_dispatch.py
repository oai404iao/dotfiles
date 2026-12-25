import datetime
import json
import shutil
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
    folder = tmp_path / 'scripts'
    folder.mkdir()
    for name in ('dispatch.py', 'memory_brief.py', 'memory_markdown.py'):
        shutil.copy(SCRIPT.with_name(name), folder)
    Path('memory/user').mkdir(parents=True)
    Path('memory/user/preferences.md').write_text(
        '## 回复语言\n默认简体中文。\n## 部署服务的访问范围\n不要擅加 localhost 或防火墙限制。\n'
    )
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


def invoke(*args, task=TASK):
    return subprocess.run(
        [sys.executable, 'scripts/dispatch.py', *args],
        check=False,
        input=task,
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
    role, delivered = calls()[-1][-2:]
    assert role == 'builder'
    assert delivered.endswith(TASK) and delivered.count(TASK) == 1
    assert 'memory/user/preferences.md' in delivered
    packet = Path(".local/state/hc-bot/dispatch-pending/t7")
    assert packet.stat().st_mode & 0o777 == 0o600
    home.unlink()
    Path('memory/user/preferences.md').write_text('## 回复语言\n已更新\n')
    assert invoke(*RECOVER[:2]).returncode != 0
    result = invoke(*RECOVER)
    assert json.loads(result.stdout)["first_message"] == "recovered"
    assert json.loads(result.stdout)["started"] is False
    assert not packet.exists()
    assert invoke(*RECOVER).returncode != 0
    assert [c for c in calls() if c[0] == "send"] == [
        ["send", "--json", "--if", "idle", "t7", GUIDE + "\n\n" + delivered]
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
    delivered = calls()[-1][-1]
    assert delivered.endswith(TASK) and 'search.sh' in delivered
    assert json.loads(result.stdout)["terminal"] == "t7"
    assert invoke(*RECOVER).returncode != 0  # get still reports t1
    Path("get").write_text(no_parent)
    assert invoke(*RECOVER).returncode == 0
    assert invoke(*RECOVER).returncode != 0
    assert [c[-1] for c in calls() if c[0] == "send"] == [GUIDE + "\n\n" + delivered]
    assert [row["parent"] for row in records()] == [None, None]


def test_parentless_caller_cannot_take_over(home, monkeypatch):
    assert "unsent" in invoke(*RUN).stdout
    monkeypatch.delenv("HC_TERMINAL_ID")
    Path("get").write_text(json.dumps(dict(TERM, parent=None)))
    assert invoke(*RECOVER).returncode != 0
    assert not any(c[0] == "send" for c in calls())


def test_brief_is_metadata_and_preserves_worker_bootstrap(home):
    Path('memory/infrastructure').mkdir()
    Path('memory/infrastructure/ai-amd.md').write_text('# 主机\n## GPU\n型号 gfx1151\n')
    Path('memory/infrastructure/ai.md').write_text('# 其他机器\n不相关\n')
    Path('memory/projects/hc-bot').mkdir(parents=True)
    Path('memory/projects/hc-bot/index.md').write_text('# 测试\n不相关\n')
    first = 'Read /home/hisir/.agents/skills/poteto-mode/worker.md before anything else.\n'
    body = '--- 用户消息 ---\nSSH ai-amd 部署 Gufo\n' + TASK
    task = first + 'cwd: /work\n汇报约定: ~/chat/hc-bot/bots/_shared/protocol.md\n\n' + body
    assert "unsent" in invoke(*RUN, task=task).stdout
    delivered = calls()[-1][-1]
    assert delivered.startswith(first + 'cwd: /work\n')
    assert delivered.endswith(body)
    assert 'ai-amd.md' in delivered and 'gfx1151' in delivered
    assert 'localhost' in delivered and '防火墙' in delivered
    assert '不相关' not in delivered
    assert 'gfx1151' not in json.dumps(records())
    assert not Path('INJECTED').exists()


def test_router_preview_and_cwd_role_handoff(home):
    project = Path('memory/projects/sample')
    project.mkdir(parents=True)
    (project / 'index.md').write_text('---\nkeywords:\n- repo_name\n---\n# 示例\n## 定位\n只读实例\n')
    (project / 'asr.md').write_text('# 语音识别\n## ASR\n细节不自动传递\n')
    Path('bots/builder').mkdir(parents=True)
    Path('bots/builder/MEMORY.md').write_text('## Learned Patterns\n- 只供开发者参考\n')
    router = invoke('brief', 'repo_name', 'ASR').stdout
    assert '默认简体中文' in router and '只读实例' in router
    assert 'asr.md#语音识别' in router and '细节不自动传递' not in router
    assert '只供开发者参考' not in router
    assert not Path('calls').exists()
    Path('memory/user/preferences.md').write_text('## 回复语言\n刚更新\n')
    assert 'unsent' in invoke('run', '--name', 'child', '--cwd', '/work/repo_name/src', 'builder').stdout
    delivered = calls()[-1][-1]
    assert '只供开发者参考' in delivered and '只读实例' in delivered and '刚更新' in delivered


def test_forwarded_task_refreshes_memory_only_in_metadata(home):
    Path('run').write_text(json.dumps(dict(TERM, first_message={'sent': True, 'started': True})))
    parent = 'cwd: /work\n\n--- 用户消息 ---\n原文中的【只读记忆摘要】也保留\n'
    assert invoke(*RUN, task=parent).returncode == 0
    first = calls()[-1][-1]
    Path('memory/user/preferences.md').write_text('## 回复语言\n新偏好\n')
    assert invoke(*RUN, task=first).returncode == 0
    second = calls()[-1][-1]
    assert second.endswith(parent.split('\n\n', 1)[1])
    assert '默认简体中文' not in second and '新偏好' in second
    assert second.count('search.sh') == 1


def test_brief_does_not_copy_private_material_or_follow_links(home):
    for name in ('.local/tasks/x.md', '.local/journal/x.md', 'memory/user/profile.md', 'memory.md'):
        file = Path(name)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('# x\n不要复制\n')
    infra = Path('memory/infrastructure')
    infra.mkdir()
    (infra / 'linked.md').symlink_to(Path('memory.md').resolve())
    (infra / 'box.md').write_text(
        '# box\n## 授权\n不要复制\n## 资源\n- 机器备注\n- API_KEY=不要复制\n'
        '```\n## 假标题\n不要复制\n```\n'
    )
    preview = invoke('brief', 'linked', 'box', 'profile').stdout
    assert '机器备注' in preview and '不要复制' not in preview
    assert '历史记录不授予权限' in preview
    Path('.local/sleep-issues').mkdir()
    Path('.local/sleep-issues/forget-test.json').touch()
    assert '机器备注' not in invoke('brief', 'box').stdout


def test_brief_budget_never_truncates_task(home):
    for pattern in ('projects/{}/index.md', 'infrastructure/{}.md', 'knowledge/{}.md'):
        for name in ('alpha', 'beta'):
            path = Path('memory', pattern.format(name))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'# {name}\n' + '摘' * 315)
    task = 'alpha beta\n' + '原文' * 3000
    assert 'unsent' in invoke(*RUN, task=task).stdout
    delivered = calls()[-1][-1]
    assert delivered.endswith(task)
    assert 0 < len(delivered) - len(task) <= 2002
    assert '摘' * 315 in delivered
