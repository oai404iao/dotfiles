import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/cron.py'
STATE = Path('.local/cron.json')


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setenv('HC_TERMINAL_ID', 't1')
    Path('scripts').mkdir()
    shutil.copy(SCRIPT, 'scripts/cron.py')
    Path('hc').write_text(f'#!{sys.executable}\n' + '''
import json, sys
from pathlib import Path
cmd, _, *args = sys.argv[1:]
with open('calls', 'a') as log:
    print(json.dumps([cmd, *args]), file=log)
response = Path(cmd + (args[0] if cmd == 'get' else ''))
code = int(response.with_suffix('.code').read_text()) if response.with_suffix('.code').exists() else 0
print(response.read_text(), file=sys.stderr if code else sys.stdout)
sys.exit(code)
''')
    Path('hc').chmod(0o700)
    Path('herdr-app').write_text(f'#!{sys.executable}\nfrom pathlib import Path\nprint(Path("spaces").read_text())')
    Path('herdr-app').chmod(0o700)
    Path('spaces').write_text(json.dumps(dict(spaces=[
        dict(machine='remote', name='hc-bot', id='remote/sp2'), dict(machine=None, name='hc-bot', id='sp1')])))
    Path('label').write_text('{}')
    Path('run').write_text('{"address":"t1"}')
    Path('wait').write_text('{}')
    Path('send').write_text('{"started":true,"status":"idle","turn":0}')
    terminal('idle')


def terminal(state, address='t1', task='sleep', turn=0):
    Path('get' + address).write_text(json.dumps(dict(
        address=address, cwd=os.getcwd(), argv=['pi'], parent=None, template=None,
        state='live', status=dict(app='pi', state=state), turn=turn, name='cron-' + task)))


def invoke(*args, code=0):
    Path('calls').write_text('')
    result = subprocess.run([sys.executable, 'scripts/cron.py', *args])
    assert result.returncode == code, STATE.with_suffix('.log').read_text()
    return [json.loads(line) for line in Path('calls').read_text().splitlines()]


def test_receipt_and_shared_window():
    calls = invoke('sleep')
    assert calls[0] == ['run', '--bg', '--no-parent', '--cwd', os.getcwd(), '--name', 'cron-sleep', '--label', 'herdr.space=sp1', '--', 'pi']
    assert calls[-1][:4] == ['send', '--if', 'idle', 't1']
    assert 'scripts/sleep_fanout.py' in calls[-1][-1] and '--review' in calls[-1][-1]
    data = json.loads(STATE.read_text())
    pending = data['pending']
    assert 'last_success' not in data
    assert datetime.fromisoformat(pending['until']) - datetime.fromisoformat(data['since']) == timedelta(days=1)
    terminal('done', turn=1)
    invoke('sleep', '--success', pending['token'], code=1)
    assert 'last_success' not in json.loads(STATE.read_text())
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    calls = invoke('sleep')
    assert ['label', 't1', 'herdr.space=sp1'] in calls
    assert calls[-1][:2] == ['send', 't1']
    assert data['since'] in calls[-1][-1]
    terminal('working', turn=1)
    token = calls[-1][-1].split('--success ')[1].split('。')[0]
    until = calls[-1][-1].split('--until ')[1].split('。')[0]
    invoke('sleep', '--success', pending['token'], code=1)
    invoke('sleep', '--success', token)
    data = json.loads(STATE.read_text())
    assert 'pending' not in data
    assert data['last_success'] == until
    terminal('done', turn=2)
    terminal('idle', 't2', 'deep-sleep')
    Path('run').write_text('{"address":"t2"}')
    Path('send').write_text('{"started":true,"status":"idle","turn":0}')
    data['last_success'] = (datetime.fromisoformat(until) - timedelta(hours=1)).isoformat()
    STATE.write_text(json.dumps(data))
    calls = invoke('deep-sleep')
    assert 'herdr.space=sp1' in calls[1]
    assert '--since ' + data['last_success'] in calls[-1][-1]
    assert json.loads(STATE.read_text())['tasks'] == {'sleep': 't1', 'deep-sleep': 't2'}


def test_failed_weekly_daily_catches_up_without_weekly_receipt(monkeypatch):
    terminal('idle', task='deep-sleep')
    prompt = invoke('deep-sleep')[-1][-1]
    assert prompt.index('sleep_fanout.py') < prompt.index('deep_sleep.py') < prompt.index('--success')
    data = json.loads(STATE.read_text())
    old = data['pending']['token']
    assert 'last_success' not in data
    terminal('working', task='deep-sleep')
    assert invoke('sleep', code=1) == [['get', 't1']]
    terminal('done', task='deep-sleep', turn=1)
    terminal('idle', 't2')
    Path('run').write_text('{"address":"t2"}')
    prompt = invoke('sleep')[-1][-1]
    assert data['since'] in prompt and 'deep_sleep.py' not in prompt
    daily = json.loads(STATE.read_text())['pending']
    monkeypatch.setenv('HC_TERMINAL_ID', 't2')
    terminal('working', 't2')
    invoke('sleep', '--success', daily['token'])
    monkeypatch.setenv('HC_TERMINAL_ID', 't1')
    invoke('deep-sleep', '--success', old, code=1)
    assert json.loads(STATE.read_text())['last_success'] == daily['until']


@pytest.mark.parametrize('state', ['working', 'blocked', 'error', None])
def test_unsafe_router_stops_both_jobs(state):
    invoke('sleep')
    terminal(state)
    assert invoke('deep-sleep', code=1) == [['get', 't1']]
    assert 'skip' in STATE.with_suffix('.log').read_text()


def test_only_explicit_missing_rebinds():
    Path('send').write_text('{"started":false,"turn":0}')
    invoke('sleep', code=1)
    assert 'pending' not in json.loads(STATE.read_text())
    Path('gett1.code').write_text('3')
    Path('gett1').write_text('{"error":{"kind":"unavailable"}}')
    assert invoke('sleep', code=1) == [['get', 't1']]
    Path('gett1').write_text('{"error":{"kind":"not_found"}}')
    Path('run').write_text('{"address":"t2"}')
    terminal('idle', 't2')
    assert invoke('sleep', code=1)[1][0] == 'run'
    assert json.loads(STATE.read_text())['tasks']['sleep'] == 't2'


def test_offline_reuse_keeps_existing_space():
    invoke('sleep')
    Path('herdr-app').write_text(f'#!{sys.executable}\nraise SystemExit(1)')
    Path('ls').write_text(json.dumps(dict(terminals=[
        dict(address='remote/t2', where='hc-bot / 1'), dict(address='t1', where='hc-bot / 2')])))
    info = json.loads(Path('gett1').read_text())
    info['labels'] = {'herdr.space': 'sp1'}
    Path('gett1').write_text(json.dumps(info))
    calls = invoke('sleep')
    assert [c[0] for c in calls] == ['get', 'ls', 'get', 'get', 'send']
    Path('ls').write_text('{"terminals":[]}')
    assert invoke("sleep")[-1][0] == "send"


def test_visible_router_stays_in_renamed_space():
    invoke('sleep')
    info = json.loads(Path('gett1').read_text())
    info['labels'] = {'herdr.space': 'sp1'}
    Path('gett1').write_text(json.dumps(info))
    Path('spaces').write_text(json.dumps(dict(spaces=[
        dict(machine=None, name='routers', id='sp1', tabs=[dict(terminals=[dict(terminal='t1')])])])))
    assert [c[0] for c in invoke('sleep')] == ['get', 'get', 'send']


def test_missing_app_dispatches_and_repairs_on_reuse():
    Path('herdr-app').rename('offline')
    Path('ls').write_text('{"terminals":[]}')
    terminal('idle', task='deep-sleep')
    calls = invoke('deep-sleep')
    assert '--label' not in next(c for c in calls if c[0] == 'run')
    assert calls[-1][0] == 'send'
    assert 'visibility degraded' in STATE.with_suffix('.log').read_text()
    assert json.loads(STATE.read_text())['pending']['task'] == 'deep-sleep'
    Path('offline').rename('herdr-app')
    assert ['label', 't1', 'herdr.space=sp1'] in invoke('deep-sleep')
