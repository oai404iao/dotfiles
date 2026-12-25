import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/cron.py'
STATE = Path('.local/cron.json')


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    (tmp_path / 'repo').mkdir()
    monkeypatch.chdir(tmp_path / 'repo')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('PATH', os.getcwd())
    monkeypatch.setenv('HC_TERMINAL_ID', 't1')
    Path('scripts').mkdir()
    shutil.copy(SCRIPT, 'scripts/cron.py')
    shutil.copy(SCRIPT.with_name('sleep_fanout.py'), 'scripts')
    shutil.copy(SCRIPT.with_name('sleep_issues.py'), 'scripts')
    Path('hc').write_text(f'#!{sys.executable}\n' + '''
import json, sys, os, subprocess
from pathlib import Path
cmd, _, *args = sys.argv[1:]
with open('calls', 'a') as log:
    print(json.dumps([cmd, *args]), file=log)
if cmd == 'run' and '--worker' in args:
    assert '--no-parent' in args and 'herdr.space=sp1' in args
    proc = subprocess.Popen(args[args.index('--')+1:], env={**os.environ, 'HC_TERMINAL_ID':'t9'},
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path('gett9').write_text(json.dumps(dict(pid=proc.pid)))
    print(json.dumps(dict(address='t9')))
    sys.exit()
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
        address=address, pid=os.getpid(), cwd=os.getcwd(), argv=['pi'], parent=None, template=None,
        state='live', status=dict(app='pi', state=state), turn=turn, name='cron-' + task)))


def invoke(*args, code=0):
    Path('calls').write_text('')
    result = subprocess.run([sys.executable, 'scripts/cron.py', *args])
    assert result.returncode == code, STATE.with_suffix('.log').read_text()
    return [json.loads(line) for line in Path('calls').read_text().splitlines()]


def inventory(sources):
    data = json.loads(STATE.read_text())
    pending = data['pending']
    folder = Path(pending['queue'])
    (folder / 'inventory.json').write_text(json.dumps(dict(since=data['since'], until=pending['until'], sources=sources)))
    (folder / 'ready.json').write_text('{}')
    (folder / 'reports.json').write_text('[]')


def test_pending_queue_resumes_without_receipt_or_failure():
    prompt = invoke('sleep')[-1][-1]
    inventory(['session:1'])
    pending = json.loads(STATE.read_text())['pending']
    assert pending['queue'] in prompt and '--queue' in prompt
    assert pending["token"] not in prompt
    terminal('working')
    invoke('sleep', '--success', prompt.split('--success ')[1].split('。')[0], code=4)
    terminal('done', turn=1)
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    invoke('sleep')
    data = json.loads(STATE.read_text())
    assert 'last_success' not in data
    assert data['pending']['until'] == pending['until'] and data['pending']['queue'] == pending['queue']
    assert not list(Path('.local/sleep-issues').glob('failure-*'))


def test_receipt_requires_router_process_and_original_private_binding():
    prompt = invoke('sleep')[-1][-1]
    path = Path(prompt.split('--success ')[1].split('。')[0])
    inventory([])
    terminal('working')
    router = Path('gett1')
    router.write_text(json.dumps(dict(json.loads(router.read_text()), pid=1)))
    invoke('sleep', '--success', path, code=1)
    terminal('working')
    original = path.read_text()
    path.write_text(json.dumps(dict(json.loads(original), token='wrong')))
    invoke('sleep', '--success', path, code=1)
    path.write_text(json.dumps(dict(json.loads(original), since='changed')))
    invoke('sleep', '--success', path, code=1)
    path.write_text(original)
    invoke('sleep', '--success', path)
    invoke('sleep', '--success', path, code=1)
    assert STATE.with_suffix('.log').read_text().count('success through') == 1


def test_no_direct_scheduled_reader_or_invisible_fallback():
    invoke('sleep')
    inventory([])
    terminal('working')
    folder = json.loads(STATE.read_text())['pending']['queue']
    cmd = [sys.executable, 'scripts/sleep_fanout.py', folder, '--scheduled', '--turn', '0']
    assert b'require --queue' in subprocess.run(cmd, capture_output=True).stderr
    Path('spaces').write_text('{"spaces":[]}')
    result = subprocess.run(cmd + ['--queue'], capture_output=True)
    assert result.returncode == 1 and b'cannot identify' in result.stderr
    assert not list(Path(folder).glob('*.log'))
    assert list(Path('.local/sleep-issues').glob('failure-*'))


@pytest.mark.parametrize('first,second', [('sleep', 'deep-sleep'), ('deep-sleep', 'sleep')])
def test_shared_incremental_queue_does_not_transfer_receipt(first, second):
    terminal('idle', task=first)
    invoke(first)
    inventory(['session:1'])
    old = json.loads(STATE.read_text())['pending']
    terminal('done', task=first, turn=1)
    terminal('idle', 't2', second)
    Path('run').write_text('{"address":"t2"}')
    prompt = invoke(second)[-1][-1]
    data = json.loads(STATE.read_text())
    current = data['pending']
    assert (current['queue'], current['until']) == (old['queue'], old['until'])
    assert current['task'] == second and current['token'] != old['token']
    assert ('deep_sleep.py' in prompt) == (second == 'deep-sleep')
    assert 'last_success' not in data
    assert not list(Path('.local/sleep-issues').glob('failure-*'))


def test_abnormal_weekly_exit_is_recorded_without_losing_incremental_queue():
    terminal('idle', task='deep-sleep')
    invoke('deep-sleep')
    inventory([])
    old = json.loads(STATE.read_text())['pending']
    Path('gett1').write_text('{"state":"finished","exit_code":1}')
    terminal('idle', 't2')
    Path('run').write_text('{"address":"t2"}')
    invoke('sleep')
    assert json.loads(STATE.read_text())['pending']['queue'] == old['queue']
    notice, = Path('.local/sleep-issues').glob('failure-*')
    failure = json.loads(notice.read_text())
    assert failure['source'] == ['deep-sleep', old['until'], 't1', 'abnormal exit']
    assert failure['detail']['exit_code'] == 1


def test_receipt_and_shared_window():
    calls = invoke('sleep')
    assert calls[0] == ['run', '--bg', '--no-parent', '--cwd', os.getcwd(), '--name', 'cron-sleep', '--label', 'herdr.space=sp1', '--', 'pi']
    assert calls[-1][:4] == ['send', '--if', 'idle', 't1']
    assert 'scripts/sleep_fanout.py' in calls[-1][-1] and '--review' in calls[-1][-1]
    data = json.loads(STATE.read_text())
    pending = data['pending']
    original = calls[-1][-1].split('--success ')[1].split('。')[0]
    assert pending['token'] not in str(calls)
    assert 'last_success' not in data
    assert datetime.fromisoformat(pending['until']) - datetime.fromisoformat(data['since']) == timedelta(days=1)
    terminal('done', turn=1)
    invoke('sleep', '--success', original, code=1)
    assert 'last_success' not in json.loads(STATE.read_text())
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    calls = invoke('sleep')
    assert ['label', 't1', 'herdr.space=sp1'] in calls
    assert calls[-1][:2] == ['send', 't1']
    assert data['since'] in calls[-1][-1]
    terminal('working', turn=1)
    receipt = calls[-1][-1].split('--success ')[1].split('。')[0]
    until = calls[-1][-1].split('--until ')[1].split('。')[0]
    invoke('sleep', '--success', original, code=1)
    inventory([])
    invoke('sleep', '--success', receipt)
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
    old = prompt.split('--success ')[1].split('。')[0]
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
    inventory([])
    invoke('sleep', '--success', prompt.split('--success ')[1].split('。')[0])
    monkeypatch.setenv('HC_TERMINAL_ID', 't1')
    invoke('deep-sleep', '--success', old, code=1)
    assert json.loads(STATE.read_text())['last_success'] == daily['until']


@pytest.mark.parametrize('state', ['working', 'blocked', 'error', None])
def test_unsafe_router_stops_both_jobs(state):
    invoke('sleep')
    terminal(state)
    assert invoke('deep-sleep', code=1) == [['get', 't1']]
    assert 'skip' in STATE.with_suffix('.log').read_text()
    assert list(Path('.local/sleep-issues').glob('failure-*.json'))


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


@pytest.mark.parametrize('state', ['blocked', 'error'])
def test_failure_names_terminal_and_safe_state(state):
    invoke('sleep')
    terminal(state)
    invoke('deep-sleep', code=1)
    notice, = Path('.local/sleep-issues').glob('failure-*.json')
    assert json.loads(notice.read_text())['detail'] == dict(terminal='t1', state=state)
    assert json.loads(STATE.read_text())['pending']['token'] not in notice.read_text()


def wait_until(ready):
    deadline = time.monotonic() + 5
    while not ready():
        if time.monotonic() >= deadline:
            pytest.fail('Timed out waiting for the scheduled queue worker')
        time.sleep(.05)


def test_scheduled_queue_hands_off_once_and_rotates_receipt():
    receipt = invoke('sleep')[-1][-1].split('--success ')[1].split('。')[0]
    inventory(['session:1'])
    old = json.loads(STATE.read_text())['pending']
    terminal('working')
    command = [sys.executable, 'scripts/sleep_fanout.py', old['queue'], '--scheduled', '--queue', '--turn', '0']
    subprocess.run(command, check=True)
    subprocess.run(command, check=True)
    assert subprocess.run([sys.executable, 'scripts/cron.py', 'deep-sleep']).returncode == 4
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    terminal('done', turn=1)
    wait_until(lambda: json.loads(STATE.read_text())['pending']['turn'] == 1)
    current = json.loads(STATE.read_text())['pending']
    assert current['turn'] == 1 and current['token'] != old['token']
    assert len([line for line in Path('calls').read_text().splitlines() if json.loads(line)[0] == 'send']) == 2
    assert not list(Path('.local/sleep-issues').glob('failure-*'))
    terminal('working', turn=1)
    assert subprocess.run(command).returncode == 1
    invoke('sleep', '--success', receipt, code=1)


def test_queue_cannot_handoff_after_unrelated_turn():
    invoke('sleep')
    inventory(['session:1'])
    pending = json.loads(STATE.read_text())['pending']
    terminal('working')
    subprocess.run([sys.executable, 'scripts/sleep_fanout.py', pending['queue'],
                    '--scheduled', '--queue', '--turn', '0'], check=True)
    terminal('done', turn=2)
    wait_until(lambda: any(Path('.local/sleep-issues').glob('failure-*')))
    notice, = Path('.local/sleep-issues').glob('failure-*')
    assert 'dispatch' in notice.read_text()
    assert json.loads(STATE.read_text())['pending'] == pending
    assert len([line for line in Path('calls').read_text().splitlines() if json.loads(line)[0] == 'send']) == 1


def test_late_extraction_cannot_crowd_out_current_review():
    terminal('done', turn=1)
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    invoke('sleep')
    inventory(['session:1'])
    folder = Path(json.loads(STATE.read_text())['pending']['queue'])
    terminal('working', turn=1)
    base = [sys.executable, 'scripts/sleep_fanout.py', folder, '--scheduled', '--queue', '--turn']
    late = subprocess.Popen(base + ['0'], stderr=subprocess.PIPE, text=True)
    current = subprocess.run(base + ['1', '--review'], capture_output=True, text=True, timeout=5)
    _, error = late.communicate(timeout=5)
    Path('send').write_text('{"started":true,"status":"done","turn":2}')
    terminal('done', turn=2)
    assert late.returncode == 1 and 'not the dispatched queue' in error
    assert current.returncode == 0 and 'scheduled queue started:' in current.stdout
    with STATE.with_suffix('.queue').open('a') as lease:
        fcntl.flock(lease, fcntl.LOCK_EX)
        assert list(folder.glob('*.log')) == [folder / 'review-1.log']
        assert json.loads(STATE.read_text())['pending']['turn'] == 2
        assert sum(json.loads(line)[0] == 'send' for line in Path('calls').read_text().splitlines()) == 2


def test_accepted_execution_error_reports_once_without_success():
    invoke('sleep')
    inventory([None])
    pending = json.loads(STATE.read_text())['pending']
    folder = Path(pending['queue'])
    terminal('working')
    subprocess.run([sys.executable, 'scripts/sleep_fanout.py', folder,
                    '--scheduled', '--queue', '--turn', '0'], check=True)
    Path('send').write_text('{"started":true,"status":"done","turn":1}')
    terminal('done', turn=1)
    with STATE.with_suffix('.queue').open('a') as lease:
        fcntl.flock(lease, fcntl.LOCK_EX)
        notice, = Path('.local/sleep-issues').glob('failure-*')
        assert json.loads(notice.read_text())['source'] == ['extract', str(folder), 'ValueError']
        assert 'queue exit 1' in (folder / 'extract-0.log').read_text()
        first, continuation = [json.loads(line)[-1] for line in Path('calls').read_text().splitlines()
                               if json.loads(line)[0] == 'send']
        assert '退出码 1' in continuation and '不消费失败或失效结果' in continuation
        data = json.loads(STATE.read_text())
        assert data['pending']['turn'] == 1 and 'last_success' not in data
