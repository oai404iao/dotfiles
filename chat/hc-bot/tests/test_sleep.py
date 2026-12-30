import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import memory_markdown
import sleep
import sleep_herdr
import sleep_issues
from sleep_sessions import retro, stamp

START = '2026-01-01T00:00:00Z'
TASK = 'task-' + 'a' * 32


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(memory_markdown, 'ROOT', tmp_path)
    local = tmp_path / '.local'
    local.mkdir()
    monkeypatch.setattr(sleep, 'ROOT', tmp_path)
    monkeypatch.setattr(sleep_herdr, 'ROOT', tmp_path)
    monkeypatch.setattr(sleep, 'LOCAL', local)
    monkeypatch.setattr(sleep, 'STATE', local / 'sleep.json')
    monkeypatch.setattr(sleep_issues, 'AREA', local / 'sleep-issues')
    monkeypatch.setattr(retro.pi_history, 'PI_SESSIONS_DIR', tmp_path / 'pi')
    monkeypatch.setattr(retro.agy_history, 'AGY_CONV_DIR', tmp_path / 'agy')
    monkeypatch.setattr(retro, 'SESSION_INDEX_PATH', tmp_path / 'session-index.jsonl')
    (tmp_path / 'pi').mkdir()
    prefs = tmp_path / memory_markdown.PREFERENCES
    prefs.parent.mkdir(parents=True)
    prefs.write_text('## 长期记忆保留什么\n只记下次需要的站点归属。\n')
    (local / 'cron.json').write_text(json.dumps(dict(last_success=START, pending={'until': '2026-01-10T00:00Z'})))


def message(body, ts='2026-01-02T12:00:00Z'):
    return dict(type='message', timestamp=ts, message=dict(role='user', content=body))


def session(name, terminal, *events, parent='', role='', ts=START):
    with retro.SESSION_INDEX_PATH.open('a') as index:
        print(json.dumps(dict(ts=ts, session_id=name, terminal=terminal, parent=parent,
                              harness='pi', role=role)), file=index)
    path = retro.pi_history.PI_SESSIONS_DIR / f'{name}.jsonl'
    path.write_text('\n'.join(map(json.dumps, [dict(type='session', id=name), *events])) + '\n')
    return path


def begin(until=None):
    now = until or datetime.now(timezone.utc)
    state = sleep.load(now)
    run = sleep.prepare(state, now)
    run.update(name=now.strftime('%Y-%m-%dT%H%M%S.%f'), terminal='t100')
    return state, run


def contents(state, run):
    window = sleep.Window(state, datetime.fromisoformat(run['until']), memory_markdown.Memory())
    return [row['text'] for row in sleep.read(window, run, run['sessions'])]


def process():
    state, run = begin()
    texts = contents(state, run)
    result = sleep.finish(state, run, list(run['sessions']), [], False)
    return result['exit_code'], texts


def state():
    return json.loads(sleep.STATE.read_text())


def reports():
    return sorted((sleep.LOCAL / 'sleep-reports').glob('*.json'))


def test_only_top_level_files_feed_sleep_and_returning_sources_are_discovered():
    missing = session('missing', 't1', message('back'))
    saved = missing.read_bytes()
    missing.unlink()
    child = session('child', 't2', message('internal'))
    nested = child.parent / 'parent.subagents/worker/sessions'
    nested.mkdir(parents=True)
    child.rename(nested / child.name)
    unlisted = child.parent / 'solo.jsonl'
    unlisted.write_text(json.dumps(dict(type='session', id='solo')) + '\n' + json.dumps(message('solo input')))
    assert process() == (0, ['solo input'])
    assert list(state()['sessions']) == ['pi:solo']
    path, = reports()
    report = json.loads(path.read_text())
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    assert report['missing'] == 2 and report['exit_code'] == 0
    assert 'solo input' not in path.read_text() + sleep.STATE.read_text()
    missing.write_bytes(saved)
    assert process() == (0, ['back'])
    assert json.loads(reports()[-1].read_text())['missing'] == 1


def test_reuse_only_this_machines_sleep_tab():
    local = dict(machine=None, name='定时任务', id='sp1', tabs=[dict(id='tb1', name='Sleep')])
    dev = dict(machine='dev', name='定时任务', id='dev/sp2', tabs=[
        dict(id='dev/tb2', name='其他'), dict(id='dev/tb3', name='Sleep')])
    spaces = [dict(machine=None, name='hc-bot', id='sp3', tabs=[]), dev, local]
    assert sleep_herdr.target(spaces) == ('sp1', local['tabs'][0])
    local['tabs'].clear()
    assert sleep_herdr.target(spaces) == ('sp1', None)
    assert sleep_herdr.target([dev]) == (None, None)
    with pytest.raises(ValueError):
        sleep_herdr.target([local, local])


def test_agy_ignores_read_only_empty_wal_but_reads_uncheckpointed_steps():
    path = retro.agy_history.AGY_CONV_DIR / 'session.db'
    path.parent.mkdir()
    wal = path.with_suffix('.db-wal')
    insert = "INSERT INTO steps VALUES (?,14,3,X'0a060880f2d6ca06',?,NULL)"
    with closing(sqlite3.connect(path)) as db:
        db.executescript('''PRAGMA journal_mode=WAL;
            CREATE TABLE trajectory_meta (cascade_id TEXT);
            CREATE TABLE trajectory_metadata_blob (id TEXT, data BLOB);
            CREATE TABLE steps (idx, step_type, status, metadata, step_payload, error_details);''')
        db.execute(insert, (0, b'\x9a\x01\x05\x12\x03old'))
        db.commit()
    assert not wal.exists()
    before = stamp(path)
    assert process() == (0, ['old'])
    assert wal.stat().st_size == 0 and stamp(path) == before
    with closing(sqlite3.connect(path)) as db:
        db.execute(insert, (1, b'\x9a\x01\x05\x12\x03new'))
        db.commit()
        assert wal.stat().st_size > 0 and path.stat().st_mtime_ns == before[0]
        assert process() == (0, ['new'])


def questionnaire(question, label, note=''):
    q = dict(question=question, options=[dict(label=label), dict(label='当地')])
    call = dict(type='toolCall', name='ask_user_question', id='call', arguments=dict(questions=[q]))
    request = dict(type='message', id='request', timestamp='2025-12-31T23:55:00Z',
                   message=dict(role='assistant', content=[call]))
    selected = dict(questionIndex=0, question=q['question'], kind='option', answer='当地')
    answer = dict(type='message', timestamp=START, parentId='request', message=dict(
        role='toolResult', toolName='ask_user_question', toolCallId='call', isError=False,
        details=dict(cancelled=False, answers=[selected], globalNote=note)))
    return request, answer


def test_worker_input_and_structured_answer_survive_without_forwarded_dispatch():
    session('worker', 't2', *questionnaire('选时区？', '撤回授权'), message('<hc from="t1">转发</hc>'), message('密码=hidden'),
            message('<hc from="t3">DONE | 仅报告</hc>\n仅限室外'), message('直接纠正'), role='builder', parent='t1')
    code, (answer, receipt, note, correction) = process()
    assert code == 0
    assert json.loads(answer)[0]['answer'] == '当地'
    assert (receipt, note, correction) == ('', '仅限室外', '直接纠正')


def test_frozen_window_preserves_future_events_without_a_second_file_change():
    session('cross', 't1', message('this window'), message('next window', '2026-01-03T00:00:00Z'))
    cutoff = datetime.fromisoformat('2026-01-03T00:00:00Z')
    current, run = begin(cutoff)
    assert contents(current, run) == ['this window']
    assert sleep.preview(run, ['1'])['1']['positions'] == [2]
    sleep.finish(current, run, ['1'], [], False)
    assert process() == (0, ['next window'])
    assert process() == (0, [])


def test_new_sessions_and_concurrent_input_do_not_follow_the_sleep_clock():
    path = session('one', 't1', message('before', '2025-12-31T00:00Z'), message('first'))
    current, run = begin(datetime.fromisoformat('2026-01-03T00:00:00Z'))
    with path.open('a') as file:
        print(json.dumps(message('normal chat', '2026-01-03T00:01Z')), file=file)
    session('two', 't1', message('new topic', '2026-01-03T00:02Z'))
    agents = sleep.LOCAL / 'sleep-agents/test'
    agents.mkdir(parents=True)
    (agents / 'agent.jsonl').write_bytes(path.read_bytes())
    assert contents(current, run) == ['first']
    sleep.finish(current, run, ['1'], [], False)
    assert process() == (0, ['normal chat', 'new topic'])
    assert process() == (0, [])


def test_refused_positions_keep_the_gap_open_after_independent_new_input():
    path = session('a', 't1', message('same'), *questionnaire('original', 'UTC'))
    session('b', 't2', message('second'))
    current, run = begin()
    assert sleep.finish(current, run, [], ['1', '2'], False)['exit_code'] == 1
    old = state()['refused']
    _, updated = questionnaire('original', 'UTC', 'new note')
    with path.open('a') as f:
        for ev in [message('same'), *questionnaire('different', 'UTC'), message('independent')]:
            print(json.dumps(ev), file=f)
    code, texts = process()
    assert code == 1 and texts[0] == 'same' and texts[-1] == 'independent'
    assert json.loads(texts[1])[0]['question'] == 'different'
    assert not state()['sessions'] and state()['refused'] == old
    assert set(state()['later']['pi:a']) == {'5', '7', '8'}
    assert process() == (1, [])
    assert json.loads(reports()[-1].read_text())['held'] == {'pi:a': [2, 4], 'pi:b': [2]}
    records = path.read_text().splitlines()
    records[3] = json.dumps(updated)
    path.write_text('\n'.join(records) + '\n')
    assert process() == (1, [])


def test_legacy_progress_and_preregistered_refusal_stay_separate():
    current = sleep.load(datetime.now(timezone.utc))
    current['sessions']['pi:a'] = dict(pos=2)
    current['refused'] = [{'pi:a': [{'pos': 3, 'digest': sleep.fingerprint('refused')}]}]
    current['later'] = {'pi:a': {'4': sleep.fingerprint('already read')}}
    sleep.save(sleep.STATE, current)
    session('a', 't1', *(message(text) for text in ('previous', 'refused', 'already read', 'fresh')))
    assert process() == (1, ['fresh'])
    assert state()['sessions'] == current['sessions']
    assert state()['refused'] == current['refused']
    assert process() == (1, [])


def test_pending_source_rechecked_without_exposing_cached_claim():
    session('a', 't1', message('first'), message('second'))
    assert process() == (0, ['first', 'second'])
    current = state()
    current['pending']['old'] = dict(sources=[dict(session='pi:a', pos=2)], claim='old claim')
    sleep.save(sleep.STATE, current)
    current, run = begin()
    assert contents(current, run) == ['first']
    assert 'old claim' not in json.dumps(run)
    assert sleep.finish(current, run, [], [], False)['exit_code'] == 1
    assert process() == (0, ['first'])
    assert not state()['pending'] and state()['sessions']['pi:a']['pos'] == 3


def test_exclusions_by_alias_and_header_cover_questions_and_rechecks():
    path = session('actual', 't1', *questionnaire('first', 'UTC'), message('hidden'), message('ok'))
    path.rename(path.with_name('date_stale.jsonl'))
    current, run = begin()
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'exclude.json').write_text(json.dumps({'sources': [dict(session='pi:stale', pos=2),
                                                                   dict(session='actual', pos=4)]}))
    with pytest.raises(ValueError):
        contents(current, run)
    assert sleep.finish(current, run, ['1'], [], False)['exit_code'] == 1
    assert not state()['sessions']
    assert process() == (0, ['ok'])
    assert list(state()['sessions']) == ['pi:actual']


def task():
    tasks = sleep.LOCAL / 'tasks'
    tasks.mkdir()
    (tasks / (TASK + '.md')).write_text(f'---\nid: {TASK}\nrouter: t1\nworkers: [t2]\n---\n# Field\n')
    return tasks


def test_blocked_task_does_not_block_independent_sessions():
    tasks = task()
    session('a', 't2', message('protected'))
    session('b', 't3', message('normal 撤回授权示例'))
    current, run = begin()
    (tasks / 'hold.md').write_text(f'# 撤回待处理：Field\n待处理原文位置：{TASK}\n')
    with pytest.raises(ValueError):
        contents(current, run)
    sleep_issues.AREA.mkdir()
    (sleep_issues.AREA / 'forget-a.json').touch()
    assert process() == (0, ['normal 撤回授权示例'])


def test_duplicate_header_and_broken_file_do_not_consume_other_sessions():
    path = session('same', 't1', message('A'))
    duplicate = path.with_name('date_other.jsonl')
    duplicate.write_text(path.read_text().replace('A', 'B'))
    broken = session('broken', 't2', message('old'))
    original = broken.read_text()
    broken.write_text(original + '{')
    session('good', 't3', message('readable'))
    assert process() == (1, ['readable'])
    assert list(state()['sessions']) == ['pi:good']
    duplicate.unlink()
    broken.write_text(original)
    assert process() == (0, ['old', 'A'])


def test_reader_can_only_read_assigned_positions_and_cannot_finish(capsys):
    long_text = 'A' * 41000
    session('one', 't1', message(long_text))
    session('two', 't2', message('B'))
    current, run = begin()
    run['readers']['t101'] = ['1']
    current['active'] = run
    args = argparse.Namespace(action='read', ids=['1'], pos=2, refused=[])
    sleep.operate(current, args, 't101')
    assert json.loads(capsys.readouterr().out)['text'] == long_text
    args.action = 'finish'
    with pytest.raises(PermissionError):
        sleep.operate(current, args, 't101')
    args.action, args.ids = 'read', ['2']
    with pytest.raises(ValueError):
        sleep.operate(current, args, 't101')
    assert sleep.finish(current, run, ['2'], [], False)['unread'] == ['1']
    assert process() == (0, [long_text])


@pytest.fixture
def local_core(monkeypatch, tmp_path):
    hc = tmp_path / 'hc'
    hc.write_text('''#!/bin/sh
echo "$*" >> commands
test "$1" != rm || exit 3
echo '{"address":"t2"}'
''')
    hc.chmod(0o700)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setattr(sys, 'argv', ['sleep.py'])
    mask = os.umask(0o077)
    yield tmp_path / 'commands'
    os.umask(mask)


def test_no_window_starts_adoptable_local_sleep(local_core, capsys):
    session('sample', 't1', message('not for argv'))
    sleep.main()
    launch = local_core.read_text()
    assert launch.startswith('run --json --bg --rm --cwd ')
    assert '--no-parent' in launch and '-- pi --session-dir ' in launch
    assert 'not for argv' not in launch and ' -p ' not in launch
    assert '--label herdr.space=sp-hc-bot-sleep --label herdr.tab=tb-hc-bot-sleep' in launch
    assert 'Sleep terminal: t2' in capsys.readouterr().out


def test_lost_window_after_background_tab_creation_does_not_abort(local_core, tmp_path, capsys):
    app = tmp_path / 'herdr-app'
    app.write_text('''#!/bin/sh
test ! -e created || exit 2
case "$1 $2" in
    'ls ') echo '{"spaces":[{"machine":null,"name":"定时任务","id":"sp1","tabs":[]}]}' ;;
    'do tab.new') echo "$3" > created; echo '{"space":"sp1","tab":"tb1","terminal":"t1"}' ;;
    *) exit 1 ;;
esac
''')
    app.chmod(0o700)
    sleep.main()
    args = json.loads((tmp_path / 'created').read_text())
    assert (args['space'], args['name'], args['focus']) == ('sp1', 'Sleep', False)
    launch, kill, remove = local_core.read_text().rsplit('\n', 3)[:3]
    assert '--label herdr.space=sp1 --label herdr.tab=tb1' in launch
    assert (kill, remove) == ('kill --json t1', 'rm --json t1')
    assert state()['active']['terminal'] == 't2'
    assert 'Sleep terminal: t2' in capsys.readouterr().out


def test_note_and_receipt_after_gap_are_only_read_once():
    session('a', 't1', message('held'), message('<hc from="t2">DONE | ok</hc>\nnew user note'))
    current = sleep.load(datetime.now(timezone.utc))
    current['refused'] = [{'pi:a': [{'pos': 2, 'digest': sleep.fingerprint('held')}]}]
    sleep.save(sleep.STATE, current)
    assert process() == (1, ['', 'new user note'])
    assert process() == (1, [])
    assert not state()['sessions'] and state()['refused'] == current['refused']


def test_disabled_source_retires_entire_pending_proposal_without_replay():
    session('a', 't1', message('old'), message('visible correction'))
    current = sleep.load(datetime.now(timezone.utc))
    current['sessions']['pi:a'] = {'pos': 3}
    current['pending']['p'] = dict(sources=[dict(session='pi:a', pos=n) for n in (2, 3)])
    sleep.save(sleep.STATE, current)
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'hold.json').write_text(json.dumps({'sources': [dict(session='pi:a', pos=2)]}))
    assert process() == (0, [])
    assert not state()['pending']
    assert json.loads(reports()[-1].read_text())['inactive_pending'] == 1
    assert process() == (0, [])


def test_draft_reference_only_reopens_exact_allowed_position_for_owner(capsys):
    session('a', 't1', message('fact for draft'), message('unrelated'))
    current = sleep.load(datetime.now(timezone.utc))
    current['sessions']['pi:a'] = {'pos': 3}
    sleep.save(sleep.STATE, current)
    draft = sleep.LOCAL / 'memory-drafts.md'
    draft.write_text('memory/user/preferences.md#Fact\nSource: pi:a:2\nBlocker: staged page')
    draft.chmod(0o600)
    current, run = begin()
    assert not run['sessions']
    current['active'] = run
    run['readers']['t101'] = []
    args = argparse.Namespace(action='draft', ids=['pi:a:2'])
    with pytest.raises(PermissionError):
        sleep.operate(current, args, 't101')
    sleep.operate(current, args, run['terminal'])
    assert json.loads(capsys.readouterr().out)['text'] == 'fact for draft'
    with pytest.raises(ValueError):
        sleep.draft_source(current, run, 'pi:a:3')
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'hold.json').write_text(json.dumps({'sources': [dict(session='pi:a', pos=2)]}))
    with pytest.raises(ValueError):
        sleep.draft_source(current, run, 'pi:a:2')
    assert state()['sessions']['pi:a']['pos'] == 3
