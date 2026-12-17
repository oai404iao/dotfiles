import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / '.agents/skills/router-retro/scripts/collect_sessions.py'
START = '2026-01-01T00:00:00Z'
END = '2026-01-01T00:01:00Z'


def listing(home, *args):
    output = subprocess.check_output(
        [sys.executable, '-B', str(SCRIPT), 'list', '--since', START, '--until', END, '--format', 'json', *args],
        env={**os.environ, 'HOME': str(home)}, text=True,
    )
    assert 'private' not in output
    return json.loads(output)


def write_lines(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(map(json.dumps, records)))


def test_window_models_and_received_status(tmp_path):
    state = tmp_path / '.local/state'
    pi = state / 'pi/agent/sessions'
    write_lines(pi / 'worker.jsonl', [
        {'type': 'message', 'timestamp': '2025-12-31T23:59:59Z', 'message': {'role': 'user', 'content': '双轮盲评，复审 private'}},
        *[{'type': 'message', 'timestamp': START, 'message': {'role': 'assistant', 'model': model, 'timestamp': END}} for model in ('a', 'b')],
        {'type': 'message', 'timestamp': END, 'message': {'role': 'assistant', 'model': 'late', 'stopReason': 'error'}},
    ])
    write_lines(state / 'hc-bot/session-index.jsonl', [dict(session_id='worker', terminal='t1', parent='t2', role='reviewer')])
    write_lines(state / 'hc-bot/dispatch-index.jsonl', [dict(ts=START, terminal='t1', parent='t2', role='reviewer', model='launch', first_message='recovered')])
    write_lines(pi / 'receiver.jsonl', [
        {'type': 'message', 'timestamp': ts, 'message': {'role': 'user', 'content': f'<hc from="t1 name">{tag} | private</hc>'}}
        for ts, tag in [(START, 'DONE'), (START, 'DONE'), (END, 'BLOCKED')]
    ])
    data = listing(tmp_path, '--role', 'reviewer')
    worker, = data['sessions']
    assert (worker['user_turns'], worker['errors'], worker['duration_s']) == (0, 0, 0)
    assert (worker['model'], worker['model_switched'], worker['launch_model'], worker['first_message']) == ('a,b', True, 'launch', 'recovered')
    assert data['summary']['reviews']['blind']['receipts'] == {'DONE': 1}


def test_agy_bootstrap_and_exclusive_end(tmp_path):
    folder = tmp_path / '.gemini/antigravity-cli/conversations'
    folder.mkdir(parents=True)
    text = '<hc from="t2" reach="local">Your bot home is `/home/u/bots/reviewer`.\n复审 private'.encode()
    payload = b'\x9a\x01' + bytes([len(text)+2, 18, len(text)]) + text
    with closing(sqlite3.connect(folder / 'agy.db')) as db, db:
        db.executescript('''CREATE TABLE trajectory_meta (cascade_id TEXT);
            CREATE TABLE trajectory_metadata_blob (id TEXT, data BLOB);
            CREATE TABLE steps (idx, step_type, status, metadata, step_payload, error_details);''')
        db.execute('INSERT INTO steps VALUES (0,14,3,?,?,NULL)', (bytes.fromhex('0a060880f2d6ca06'), payload))
        db.execute("INSERT INTO steps VALUES (1,17,3,X'0a0608bcf2d6ca06',NULL,'private')")
    session, = listing(tmp_path)['sessions']
    assert (session['role'], session['hc_parent'], session['purpose'], session['errors']) == ('reviewer', 't2', 'rereview', 0)
    dispatch = tmp_path / '.local/state/hc-bot/dispatch-index.jsonl'
    launch = dict(ts=START, terminal='t3', parent='t2', role='reviewer', model='launch', first_message='sent')
    write_lines(dispatch, [launch])
    linked, = listing(tmp_path)['sessions']
    assert (linked['hc_terminal'], linked['terminal_inferred'], linked['model']) == ('t3', True, '-')
    write_lines(dispatch, [launch, dict(launch, terminal='t4')])
    ambiguous, = listing(tmp_path)['sessions']
    assert ambiguous['hc_terminal'] == ''
    terminals = tmp_path / '.local/state/herdr-core/default/terminals.json'
    future = dict(address='t4', parent='t2', template='reviewer', created_ms=1767225600001)
    write_lines(terminals, [dict(terminals=dict(t4=future))])
    write_lines(dispatch, [dict(launch, ts='2026-01-01T00:00:02Z'), dict(launch, terminal='t4', first_message='unsent')])
    possible, = listing(tmp_path)['sessions']
    assert (possible['hc_terminal'], possible['first_message']) == ('t3', 'sent')


def test_review_action_precedes_checks_and_subject(tmp_path):
    pi = tmp_path / '.local/state/pi/agent/sessions'
    for i, action in enumerate(['独立代码审查，复核构建产物', '初次审查统计盲评和复审的脚本']):
        text = f'Your bot home is `/home/u/bots/reviewer`.\n任务边界: {action}'
        write_lines(pi / f'{i}.jsonl', [dict(type='message', timestamp=START, message=dict(role='user', content=text))])
    assert [s['purpose'] for s in listing(tmp_path)['sessions']] == ['review', 'review']


def candidates(home, sid, *args):
    return subprocess.run(
        [sys.executable, '-B', str(SCRIPT), 'show', sid, '--since', START, '--until', END,
         '--role', 'user', '--candidates', '--format', 'json', *args],
        env={**os.environ, 'HOME': str(home)}, text=True, capture_output=True,
    )


def test_window_candidates_keep_original_lines_and_skip_dispatch(tmp_path):
    state = tmp_path / '.local/state'
    pi = state / 'pi/agent/sessions'
    write_lines(state / 'hc-bot/session-index.jsonl', [dict(session_id='a', terminal='t1')])
    forwarded = '<hc from="t2 name">DONE | private</hc>'
    messages = ['选二', '纠正：小蓝是测试环境', forwarded, forwarded, '[System notification] private',
                '你是 hc-bot 专用定时 Router。按 private --success private',
                'Your bot home is `/home/u/bots/builder`. private', 'token=private', '好的']
    write_lines(pi / 'a.jsonl', [
        dict(type='session', id='a'),
        dict(type='message', timestamp='2025-12-31T23:59:59Z', message=dict(role='assistant', content='一甲二乙')),
        *[dict(type='message', timestamp=START, message=dict(role='user', content=[dict(type='text', text=t)])) for t in messages],
        dict(type='message', timestamp=END, message=dict(role='user', content='下一窗')),
    ])
    row, = listing(tmp_path)['sessions']
    assert (row['role'], row['user_turns']) == ('router', len(messages))
    result = candidates(tmp_path, 'a', '--max-chars', '4')
    assert result.returncode == 0, result.stderr
    assert 'private' not in result.stdout
    events = json.loads(result.stdout)['events']
    assert [e['line'] for e in events] == [3, 4, 10, 11]
    assert events[1]['truncated'] and events[2]['redacted']
    full = json.loads(candidates(tmp_path, 'a', '--full').stdout)['events']
    assert [e['content'] for e in full] == ['选二', '纠正：小蓝是测试环境', '', '好的']
    following = candidates(tmp_path, 'a', '--since', END, '--until', '2026-01-01T00:02:00Z')
    assert [e['content'] for e in json.loads(following.stdout)['events']] == ['下一窗']
    context = subprocess.check_output([sys.executable, '-B', str(SCRIPT), 'show', 'a', '--role', 'assistant',
                                      '--since', '2025-12-31T23:59:59Z', '--until', START],
                                     env={**os.environ, 'HOME': str(tmp_path)}, text=True)
    assert '一甲二乙' in context


def test_agy_unclassified_subsecond_window(tmp_path):
    folder = tmp_path / '.gemini/antigravity-cli/conversations'
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / 'agy.db')) as db, db:
        db.executescript('''CREATE TABLE trajectory_meta (cascade_id TEXT);
            CREATE TABLE trajectory_metadata_blob (id TEXT, data BLOB);
            CREATE TABLE steps (idx, step_type, status, metadata, step_payload, error_details);
            INSERT INTO steps VALUES (3,14,3,X'0a060880f2d6ca06',X'9a010512036f6c64',NULL);
            INSERT INTO steps VALUES (4,14,3,X'0a0a0880f2d6ca0610c0843d',X'9a010512036e6577',NULL);''')
    args = ('--since', '2026-01-01T00:00:00.001Z')
    row, = listing(tmp_path, *args)['sessions']
    assert (row['role'], row['user_turns']) == ('unknown', 1)
    event, = json.loads(candidates(tmp_path, 'agy', *args).stdout)['events']
    assert (event['seq'], event['content']) == (4, 'new')


def test_missing_time_is_visible_even_without_dated_events(tmp_path):
    write_lines(tmp_path / '.local/state/pi/agent/sessions/a.jsonl', [
        dict(type='message', message=dict(role='user', content='private'))])
    for cmd in [['list'], ['show', 'a', '--role', 'user']]:
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), *cmd, '--since', START, '--until', END],
                                env={**os.environ, 'HOME': str(tmp_path)}, text=True, capture_output=True)
        assert '缺少时间' in result.stderr and 'private' not in result.stdout + result.stderr


def test_forwarded_receipt_with_followup_requires_review(tmp_path):
    receipt = '<hc from="t2 builder" reach="hc send t2">DONE | private</hc>'
    note = '不对，撤回蓝图的部署授权。'
    messages = ['开始', receipt, receipt + '\n' + note, 'DONE | private',
                'DONE | private\n纠正：只查测试环境', receipt + '\n' + receipt, '好的']
    write_lines(tmp_path / '.local/state/pi/agent/sessions/a.jsonl', [
        dict(type='message', timestamp=START, message=dict(role='user', content=t)) for t in messages])
    result = candidates(tmp_path, 'a', '--full')
    assert result.returncode == 0 and 'private' not in result.stdout
    events = json.loads(result.stdout)['events']
    assert [(e['line'], e['content']) for e in events] == [
        (1, '开始'), (3, note), (5, '纠正：只查测试环境'), (7, '好的')]
    assert all(e['identity'] == 'unverified' and e['quoted_receipt'] for e in events[1:3])
