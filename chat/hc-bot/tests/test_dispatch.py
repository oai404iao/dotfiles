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
    for name in ('dispatch.py', 'memory_brief.py', 'memory_markdown.py', 'memory_status.py'):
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
    Path('memory/user/profile.md').write_text('# 画像已更新\n')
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
    assert 'ai-amd.md' in delivered and 'gfx1151' not in delivered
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
    assert '默认简体中文' in router and '只读实例' not in router
    assert 'asr.md：语音识别' in router and '细节不自动传递' not in router
    assert '只供开发者参考' not in router
    assert not Path('calls').exists()
    Path('memory/user/preferences.md').write_text('## 回复语言\n刚更新\n')
    assert 'unsent' in invoke('run', '--name', 'child', '--cwd', '/work/repo_name/src', 'builder').stdout
    delivered = calls()[-1][-1]
    assert '只供开发者参考' not in delivered and '只读实例' not in delivered and '刚更新' in delivered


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
    assert 'box.md' in preview and '机器备注' not in preview and '不要复制' not in preview
    assert '历史记录不授予权限' in preview
    Path('.local/sleep-issues').mkdir()
    Path('.local/sleep-issues/forget-test.json').touch()
    assert 'box.md' not in invoke('brief', 'box').stdout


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
    assert 0 < len(delivered) - len(task) <= 4002
    assert '摘' * 315 not in delivered


def test_ready_map_is_independent_of_task_and_cwd(home):
    infra = Path('memory/infrastructure')
    infra.mkdir()
    (infra / 'machines.md').write_text('---\nkeywords: ["Alma Server", ALMA_SERVER, 密钥]\n---\n# 机器\n## dev\n内部端口\n')
    (infra / 'ai-amd.md').write_text('---\nkeywords:\n- Gufo\n- OneJev\n---\n# 服务\n## SSH ai-amd\n身份\n')
    preview = invoke('brief').stdout
    assert 'Alma Server' in preview and 'Gufo' in preview and 'OneJev' in preview
    assert '密钥' not in preview and '内部端口' not in preview and 'ALMA_SERVER' not in preview
    assert invoke('brief', '--cwd', '/other', 'ai-amd').stdout == preview
    assert 'unsent' in invoke(*RUN, task='READY').stdout
    assert calls()[-1][-1] == preview + '\nREADY'


def test_rebootstrap_uses_verified_role_and_fresh_map(home):
    first = 'Read /home/hisir/.agents/skills/poteto-mode/worker.md before anything else.\n'
    body = '--- 用户消息 ---\n【只读记忆摘要】\n原样保留\n【记忆摘要结束】\n' + TASK
    task = first + 'cwd: /work\n【只读记忆摘要】\n旧地图\n【记忆摘要结束】\n\n' + body
    Path('get').write_text(json.dumps(dict(TERM, turn=9, first_message={'sent': True})))
    assert invoke('rebootstrap', 't7', task=task).returncode != 0
    assert invoke('rebootstrap', 't7', '--confirmed-new', task=task).returncode == 0
    message = calls()[-1][-1]
    assert calls()[-1][:-1] == ['send', '--json', '--if', 'idle', 't7']
    assert message.startswith(GUIDE + '\n\n' + first) and message.count(GUIDE) == 1
    assert '旧地图' not in message and message.endswith(body)
    assert message.count('【只读记忆地图】') == 1 and '默认简体中文' in message
    Path('get').write_text(json.dumps(dict(TERM, parent='t9')))
    assert invoke('rebootstrap', 't7', '--confirmed-new', task=task).returncode != 0
    assert sum(c[0] == 'send' for c in calls()) == 1


@pytest.mark.parametrize('change', ['forget', 'withdrawal', 'blocked', 'missing'])
def test_recovery_stops_on_invalidation(home, change):
    assert 'unsent' in invoke(*RUN).stdout
    Path('.local/sleep-issues').mkdir()
    Path('.local/tasks').mkdir()
    changes = {
        'forget': Path('.local/sleep-issues/forget-1.json').touch,
        'withdrawal': Path('.local/sleep-issues/withdrawal-1.json').touch,
        'blocked': lambda: Path('.local/tasks/revoked.md').write_text(
            '---\nstatus: blocked\n---\n# 撤回待处理：限制\n待处理原文位置：memory/user/preferences.md#回复语言\n'),
        'missing': Path('memory/user/preferences.md').unlink,
    }
    changes[change]()
    result = invoke(*RECOVER)
    assert result.returncode != 0 and '停用' in result.stderr
    assert not any(c[0] == 'send' for c in calls())


def test_withdrawal_is_not_forgetting_current_restrictions(home):
    Path('.local/tasks').mkdir(parents=True)
    Path('.local/tasks/block.md').write_text(
        '---\nstatus: blocked\n---\n# 撤回待处理：限制\n失效范围：禁止擅自限制\n'
        '待处理原文位置：memory/user/preferences.md#部署服务的访问范围\n')
    assert '不要擅加 localhost 或防火墙限制。' in invoke('brief').stdout


def test_preference_with_child_conditions_is_navigation_only(home):
    Path('memory/user/preferences.md').write_text(
        '# 用户偏好\n## 回复语言\n默认简体中文。\n### 例外\n发给访客的信要用英文。\n## 验收门槛\n直接验收。\n')
    preview = invoke('brief').stdout
    assert '回复语言' in preview and '默认简体中文。' not in preview
    assert '验收门槛：直接验收。' in preview


def test_large_map_keeps_whole_sections_or_points_to_source(home):
    Path('memory/user/preferences.md').write_text(
        '# 用户偏好\n## 回复语言\n不要拆开\n\n' + '超' * 500 + '\n## 验收门槛\n不要单摘\n\n含凭据\n')
    directory = Path('memory/knowledge')
    directory.mkdir()
    (directory / 'long.md').write_text('# 大页\n' + '正文' * 5000)
    result = invoke('brief').stdout
    assert '回复语言' in result and '验收门槛' in result
    assert '不要拆开' not in result and '不要单摘' not in result
    assert 'long.md：大页' in result and '正文' not in result
    for i in range(140):
        (directory / f'another-topic-{i}.md').write_text('# 其他主题\n')
    result = invoke('brief').stdout
    assert len(result.rstrip()) <= 4000 and '省略' in result and '--list' in result


def test_forwarded_ready_without_user_delimiter(home):
    Path('run').write_text(json.dumps(dict(TERM, first_message={'sent': True, 'started': True})))
    assert invoke(*RUN, task='READY').returncode == 0
    forwarded = calls()[-1][-1]
    Path('memory/user/preferences.md').write_text('## 回复语言\n新语言\n')
    assert invoke(*RUN, task=forwarded).returncode == 0
    refreshed = calls()[-1][-1]
    assert refreshed.count('【只读记忆地图】') == 1 and refreshed.endswith('READY')
    assert '新语言' in refreshed and '默认简体中文' not in refreshed
