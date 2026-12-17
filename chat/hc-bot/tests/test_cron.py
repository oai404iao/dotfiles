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
    assert calls[0] == ['run', '--bg', '--no-parent', '--cwd', os.getcwd(), '--name', 'cron-sleep', '--', 'pi']
    assert calls[-1][:4] == ['send', '--if', 'idle', 't1']
    data = json.loads(STATE.read_text())
    pending = data['pending']
    assert 'last_success' not in data
    assert datetime.fromisoformat(pending['until']) - datetime.fromisoformat(data['since']) == timedelta(days=1)
    terminal('done', turn=1)
    invoke('sleep', '--success', pending['token'], code=1)
    assert 'last_success' not in json.loads(STATE.read_text())
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    calls = invoke('sleep')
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
    assert '--since ' + data['last_success'] in invoke('deep-sleep')[-1][-1]
    assert json.loads(STATE.read_text())['tasks'] == {'sleep': 't1', 'deep-sleep': 't2'}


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
