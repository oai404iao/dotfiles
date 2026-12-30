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


def execute(*answers, busy=()):
    prompts = []
    replies = iter(answers)

    def model(text, *, router=False):
        prompts.append(json.loads(text.splitlines()[-1]))
        return next(replies)

    code = sleep.run(datetime.now(timezone.utc), set(busy), model)
    return code, prompts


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
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'solo input']}}])
    assert list(state()['sessions']) == ['pi:solo']
    path, = reports()
    report = json.loads(path.read_text())
    assert path.name.startswith(report['date']) and report['duration_seconds'] >= 0
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    assert report['exit_code'] == 0 and not report['errors']
    assert report['sessions'] == dict(processed=1, deferred=0, failed=0, missing=2)
    assert 'solo input' not in path.read_text()
    missing.write_bytes(saved)
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'back']}}])
    assert len(reports()) == 2 and json.loads(reports()[-1].read_text())['sessions']['missing'] == 1


def test_index_alone_is_not_a_read_failure():
    path = session('gone', 't1', message('gone'))
    path.unlink()
    path.parent.rmdir()
    assert execute() == (0, [])
    assert json.loads(reports()[0].read_text())['sessions']['missing'] == 1
    assert not state()['sessions']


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
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'old']}}])
    assert wal.stat().st_size == 0 and stamp(path) == before
    with closing(sqlite3.connect(path)) as db:
        db.execute(insert, (1, b'\x9a\x01\x05\x12\x03new'))
        db.commit()
        assert wal.stat().st_size > 0 and path.stat().st_mtime_ns == before[0]
        assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'new']}}])


def test_new_session_and_parallel_router_do_not_share_progress():
    session('first', 't1', message('before', '2025-12-31T23:59:00Z'), message('only this time'))
    session('new', 't1', message('new topic'), ts='2026-01-02T11:59:00Z')
    session('parallel', 't2', message('parallel topic'))
    code, prompts = execute({'S1': [], 'S2': [{'refs': ['missing']}]}, busy=['t1'])
    assert code == 1
    assert prompts == [dict(S1={'E1': ['input', 'only this time']}, S2={'E1': ['input', 'parallel topic']})]
    assert list(state()['sessions']) == ['pi:first']
    assert state()['since'] == START
    code, prompts = execute({'S1': [], 'S2': []})
    assert code == 0
    assert prompts[0]['S1']['E1'][1] == 'new topic'
    assert prompts[0]['S2']['E1'][1] == 'parallel topic'
    assert execute() == (0, [])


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
    code, (prompt,) = execute({'S1': []})
    assert code == 0
    assert json.loads(prompt['S1']['E1'][1])[0]['answer'] == '当地'
    assert list(prompt['S1'].values())[1:] == [['note', '仅限室外'], ['input', '直接纠正']]


def test_redacted_question_stays_out_of_reader_input():
    session('a', 't1', message('用当地时间', START), *questionnaire('密码：选择', 'UTC', '忘记密码'))
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', '用当地时间']}}])
    assert not sleep_issues.AREA.exists()


def test_failed_merge_reuses_pending_and_defers_it_while_source_active():
    path = session('original', 't1', message('A'), message('B'))
    item = dict(claim='only A', scope='field', refs=['E1'])
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [item]}, {})
    key, = state()['pending']
    with path.open('a') as file:
        print(json.dumps(message('Correction')), file=file)
    assert execute(busy=['t1']) == (1, [])
    code, (inputs, merge) = execute({'S1': []}, {key: 'skip'})
    assert code == 0
    assert inputs == {'S1': {'E1': ['input', 'Correction']}}
    assert merge[key]['sources'][0]['pos'] == 2
    assert not state()['pending']
    report = json.loads(reports()[-1].read_text())
    assert report['memory']['candidates'] == 0 and report['memory']['skipped'] == 1


def test_report_counts_accepted_results_and_only_changed_memory(tmp_path):
    session('source', 't1', message('private input'))
    task()
    session('busy', 't2', message('unrelated'))

    def reader(text):
        return {'S1': [dict(claim=claim, scope='field', refs=['E1']) for claim in ('first', 'second')]}

    def merger(text):
        first, second = json.loads(text.splitlines()[-1])
        target = tmp_path / 'memory/knowledge/field.md'
        target.parent.mkdir()
        target.write_text('private text')
        evidence = sleep.evidence_dir() / f'sleep-{first}.jsonl'
        evidence.parent.mkdir(parents=True)
        evidence.write_text('{}')
        evidence.chmod(0o600)
        return {first: 'merged', second: 'covered'}

    answers = iter([reader, merger])
    assert sleep.run(datetime.now(timezone.utc), {'t2'}, lambda text, **kw: next(answers)(text)) == 0
    path, = reports()
    report = json.loads(path.read_text())
    assert report['sessions'] == dict(processed=1, deferred=1, failed=0, missing=0)
    assert report['memory'] == dict(candidates=2, filtered=0, merged=1, covered=1, skipped=0, draft=0, conflict=0,
                                    pending=0, held=0)
    assert report['changed_files'] == ['memory/knowledge/field.md']
    assert 'private' not in path.read_text()


def test_current_retention_reaches_reader_and_old_pending_without_rereading(tmp_path):
    session('old', 't1', message('这次导出用 UTC'))
    item = dict(claim='导出用 UTC', scope='所有导出', refs=['E1'])
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [item]}, {})
    key, = state()['pending']
    prefs = tmp_path / memory_markdown.PREFERENCES
    prefs.write_text('## 长期记忆保留什么\n只留跨季沿用的决定。\n## 其他\n无关内容\n')
    session('new', 't2', message('这次导出用当地时间'))
    prompts = []
    answers = iter([{'S1': []}, {key: 'skip'}])

    def model(text, *, router=False):
        prompts.append((router, text))
        return next(answers)

    assert sleep.run(datetime.now(timezone.utc), set(), model) == 0
    assert [router for router, _ in prompts] == [False, True]
    for _, text in prompts:
        assert '只留跨季沿用的决定。' in text and '无关内容' not in text
    assert 'UTC' not in prompts[0][1]
    assert key in json.loads(prompts[1][1].splitlines()[-1])
    assert not state()['pending']


def task():
    tasks = sleep.LOCAL / 'tasks'
    tasks.mkdir()
    (tasks / (TASK + '.md')).write_text(f'---\nid: {TASK}\nrouter: t1\nworkers: [t2]\n---\n# Field\n')
    return tasks


def test_new_block_stops_next_batch(monkeypatch):
    tasks = task()
    session('a', 't1', message('first'))
    session('b', 't2', message('protected'))
    monkeypatch.setattr(sleep, 'BUDGET', 100)

    def model(prompt):
        assert 'protected' not in prompt
        (tasks / 'hold.md').write_text(f'# 撤回待处理：Field\n待处理原文位置：{TASK}\n')
        return {'S1': []}

    with pytest.raises(PermissionError):
        sleep.run(datetime.now(timezone.utc), set(), model)
    assert list(state()['sessions']) == ['pi:a']


def test_unread_correction_in_new_session_holds_only_same_task():
    task()
    session('old', 't2', message('local time'))
    item = dict(claim='local time', scope='field', refs=['E1'])
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [item]}, {})
    session('new', 't2', message('correction: UTC'))
    session('other', 't3', message('unrelated'))
    code, (reader,) = execute({'S2': []})
    assert code == 1 and len(reader) == 2
    assert 'pi:other' in state()['sessions'] and len(state()['pending']) == 1


def test_conflict_keeps_report_locations_not_router_as_task_identity():
    task()
    path = session('router', 't1', message('Field timezone'), message('<hc from="t2">DONE | local</hc>'),
                   message('<hc from="t2">CHANGES_REQUESTED | UTC</hc>'))
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [dict(claim='local', scope='field', refs=['E1'])]}, {})
    key, = state()['pending']
    assert state()['pending'][key]['sources'][0]['task'] is None
    execute({key: 'conflict'})
    with path.open('a') as f:
        print(json.dumps(message(f'<hc from="t2">APPROVED_CLEANED | {TASK}</hc>')), file=f)
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({})
    late, = state()['pending'].values()
    assert late['recheck'] and late['sources'][0]['pos'] == 5


def test_late_review_only_reopens_associated_task(tmp_path):
    task()
    session('orchestrator', 't2', message('<hc from="t1">转述</hc>'), parent='t1')
    session('reviewer', 't3', message('<hc from="t2">转述</hc>'), parent='t2')
    session('parallel', 't4', message('<hc from="t1">转述</hc>'), parent='t1')
    path = session('router', 't1', message('仅改测试机'))
    assert execute({'S1': []})[0] == 0
    evidence = tmp_path / '.local/share/hc-bot/reports/memory-evidence'
    evidence.mkdir(parents=True)
    (evidence / 'sleep-test.jsonl').write_text(json.dumps(dict(task=TASK)))
    with path.open('a') as f:
        print(json.dumps(message('<hc from="t4">DONE | unrelated</hc>')), file=f)
        print(json.dumps(message('<hc from="t3">CHANGES_REQUESTED | 复审未通过</hc>')), file=f)
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({})
    key, = state()['pending']
    code, (handoff,) = execute({key: 'conflict'})
    assert code == 0
    assert handoff[key]['recheck'] and handoff[key]['sources'][0]['task'] == TASK
    assert handoff[key]['sources'][0]['sender'] == 't3'
    assert execute() == (0, [])


def test_unreadable_session_does_not_advance_or_replay_others():
    path = session('broken', 't1', message('previous'))
    assert execute({'S1': []})[0] == 0
    saved = state()['sessions']['pi:broken']
    path.write_text(path.read_text() + json.dumps(message('unread')) + '\n{')
    session('other', 't2', message('ok'))
    assert execute({'S1': []})[0] == 1
    assert state()['sessions']['pi:broken'] == saved and 'pi:other' in state()['sessions']
    report = json.loads(reports()[-1].read_text())
    assert report['exit_code'] == 1 and report['sessions'] == dict(processed=1, deferred=0, failed=1, missing=0)
    assert report['errors'][0]['session'] == 'pi:broken'
    path.write_text(path.read_text()[:-1])
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'unread']}}])


def test_pi_header_drives_sources_progress_and_merge_without_bypassing_exclusions():
    path = session('actual', 't1', message('excluded by name'), message('excluded by header'), message('ok'))
    path = path.rename(path.with_name('date_stale.jsonl'))
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'hold.json').write_text(json.dumps({'sources': [dict(session='pi:stale', pos=2),
                                                               dict(session='actual', pos=3)]}))
    item = dict(claim='ok', scope='example', refs=['E1'])
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [item]}, {})
    key, = state()['pending']
    source, = state()['pending'][key]['sources']
    assert (source['session'], source['pos']) == ('pi:actual', 4)
    assert list(state()['sessions']) == ['pi:actual']
    assert execute({key: 'covered'})[0] == 0
    assert execute() == (0, [])
    with path.open('a') as f:
        print(json.dumps(message('next')), file=f)
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'next']}}])


def test_duplicate_header_never_overwrites_another_session():
    path = session('same', 't1', message('A'))
    duplicate = path.with_name('date_other.jsonl')
    duplicate.write_text(path.read_text().replace('A', 'B'))
    assert execute() == (1, [])
    assert not state()['sessions']
    duplicate.unlink()
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'A']}}])


def test_conflicting_registration_does_not_transfer_to_a_different_header():
    path = session('wrong', 't1', message('first'))
    original = path.read_text()
    path.write_text(original.replace('wrong', 'different'))
    assert execute() == (1, [])
    session('other', 't2', message('ok'))
    assert execute({'S1': []}) == (1, [{'S1': {'E1': ['input', 'ok']}}])
    assert list(state()['sessions']) == ['pi:other']
    report = json.loads(reports()[-1].read_text())
    assert report['errors'] == [dict(stage='collect', session='pi:different', error='identity_conflict')]
    assert report['sessions']['failed'] == 1
    path.write_text(original)
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'first']}}])


def test_long_event_gets_its_own_batch_and_only_advances_after_reader_success():
    long_text = 'begin' + 'B' * sleep.BUDGET + 'end'
    session('multiple', 't1', message('A'), message(long_text), message('C'))
    item = dict(claim='only A', scope='field', refs=['E1'])
    code, prompts = execute({'S1': [item]}, {'S1': None})
    assert code == 1 and len(prompts) == 2
    assert prompts[1] == {'S1': {'E1': ['input', long_text]}}
    key, = state()['pending']
    assert state()['sessions']['pi:multiple'] == {'pos': 2}
    error, = json.loads(reports()[-1].read_text())['errors']
    assert error['error'] == 'invalid_session' and error['pos'] == 3
    code, (retry, last, merger) = execute({'S1': []}, {'S1': []}, {key: 'skip'})
    assert code == 0 and list(merger) == [key]
    assert retry == prompts[1] and last == {'S1': {'E1': ['input', 'C']}}
    assert state()['sessions']['pi:multiple']['pos'] == 4


def test_sensitive_proposals_are_filtered_without_losing_valid_siblings():
    session('a', 't1', message('A'))
    session('b', 't2', message('B'))
    blocked = dict(claim='统计 token 数量', scope='示例', refs=['E1'])
    good = dict(claim='统计字符数', scope='示例', refs=['E1'])

    def merger(prompt):
        assert blocked['claim'] not in prompt
        proposals = json.loads(prompt.splitlines()[-1])
        key, = proposals
        assert proposals[key]['claim'] == good['claim']
        return {key: 'covered'}

    answers = iter([lambda prompt: {'S1': [blocked, good], 'S2': [blocked]}, merger])
    assert sleep.run(datetime.now(timezone.utc), set(), lambda text, **kw: next(answers)(text)) == 0
    report = json.loads(reports()[0].read_text())
    assert report['memory']['filtered'] == 2 and report['memory']['covered'] == 1
    assert report['sessions']['processed'] == 2 and not report['errors']
    assert blocked['claim'] not in sleep.STATE.read_text() + reports()[0].read_text()
    assert execute() == (0, [])


def test_sensitive_proposal_cannot_hide_invalid_refs():
    session('a', 't1', message('A'))
    item = dict(claim='统计 token 数量', scope='示例', refs=['missing'])
    assert execute({'S1': [item]})[0] == 1
    assert not state()['sessions'] and not state()['pending']
    report = json.loads(reports()[0].read_text())
    assert report['errors'][0]['error'] == 'unknown_ref' and report['memory']['filtered'] == 0


def test_filename_exclusion_covers_paired_answer_and_its_pending_suggestion():
    path = session('actual', 't1', *questionnaire('first', 'UTC'))
    path = path.rename(path.with_name('date_stale.jsonl'))
    item = dict(claim='selected', scope='example', refs=['E1'])
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [item]}, {})
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'hold.json').write_text(json.dumps({'sources': [dict(session='pi:stale', pos=2),
                                                               dict(session='pi:stale', pos=4)]}))
    with path.open('a') as f:
        for event in (*questionnaire('second', 'UTC'), message('other')):
            print(json.dumps(event), file=f)
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'other']}}])
    assert not state()['pending']


def reader_error(error):
    def model(prompt):
        users = dict(role='user', content=prompt)
        result = dict(role='assistant', stopReason='error', content=[], errorMessage=error)
        events = [json.dumps(dict(type='message_end', message=m)) for m in (users, result)]
        return sleep.parse_reply('\n'.join(events), prompt, False)
    return model


def test_policy_refusal_holds_original_inputs_as_one_batch_and_reports_append():
    a = session('a', 't1', message('synthetic first'))
    session('b', 't2', message('synthetic second'))
    refusal = 'Synthetic cybersecurity flagGED organization account'
    assert sleep.run(datetime.now(timezone.utc), set(), reader_error(refusal)) == 1
    report = json.loads(reports()[-1].read_text())
    error, = report['errors']
    assert error['scope'] == 'batch' and error['batch'] == 1 and error['error'] == 'policy_refusal'
    assert report['sessions']['failed'] == 2 and not state()['sessions']
    with a.open('a') as f:
        print(json.dumps(message('additional')), file=f)
    session('other', 't3', message('synthetic first'))
    item = dict(claim='new fact', scope='field', refs=['E1'])
    assert execute({'S1': [item], 'S2': []}) == (1, [{'S1': {'E1': ['input', 'additional']},
                                                       'S2': {'E1': ['input', 'synthetic first']}}])
    report = json.loads(reports()[-1].read_text())
    held, = report['errors']
    assert held['held'] and held['sessions'] == {'pi:a': [2], 'pi:b': [2]}
    assert report['memory']['pending'] == report['memory']['held'] == 1
    key, = state()['pending']
    assert list(state()['sessions']) == ['pi:other']
    assert execute() == (1, [])
    saved = sleep.STATE.read_text() + ''.join(p.read_text() for p in reports())
    assert 'synthetic first' not in saved and refusal not in saved
    a.write_text(a.read_text().replace('synthetic first', 'replacement'))
    code, (reader, merger) = execute({'S1': []}, {key: 'skip'})
    assert code == 1 and reader == {'S1': {'E1': ['input', 'replacement']}}
    assert merger[key]['sources'][0]['pos'] == 3 and not state()['pending']
    assert state()['sessions']['pi:a']['pos'] == 3 and 'pi:b' not in state()['sessions']


def test_unknown_reader_error_retries_normally_without_saving_raw_error():
    session('a', 't1', message('A'))
    model = reader_error('synthetic cybersecurity account error')
    assert sleep.run(datetime.now(timezone.utc), set(), model) == 1
    assert sleep.run(datetime.now(timezone.utc), set(), model) == 1
    error, = json.loads(reports()[-1].read_text())['errors']
    assert error['error'] == 'incomplete_turn' and 'synthetic' not in reports()[-1].read_text()
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'A']}}])


def test_refused_question_does_not_reenter_through_an_updated_answer():
    request, answer = questionnaire('original', 'UTC')
    path = session('a', 't1', request, answer)
    refusal = reader_error('synthetic cybersecurity flagged organization account')
    assert sleep.run(datetime.now(timezone.utc), set(), refusal) == 1
    _, updated = questionnaire('original', 'UTC', 'additional note')
    rows = path.read_text().splitlines()[:2]
    path.write_text('\n'.join([*rows, json.dumps(message('independent')), json.dumps(updated)]) + '\n')
    assert execute({'S1': []}) == (1, [{'S1': {'E1': ['input', 'independent']}}])
    assert execute() == (1, [])


def test_refusal_is_position_specific_and_exclusion_does_not_allow_full_history_merge():
    path = session('a', 't1', dict(message('repeat'), id='old'))
    refusal = reader_error('synthetic cybersecurity flagged organization account')
    assert sleep.run(datetime.now(timezone.utc), set(), refusal) == 1
    with path.open('a') as f:
        print(json.dumps(dict(message('repeat'), id='new')), file=f)
    item = dict(claim='new', scope='example', refs=['E1'])
    assert execute({'S1': [item]}) == (1, [{'S1': {'E1': ['input', 'repeat']}}])
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'hold.json').write_text(json.dumps({'sources': [dict(session='pi:a', pos=2)]}))
    assert execute() == (1, [])
    report = json.loads(reports()[-1].read_text())
    assert report['memory']['held'] == 1 and report['errors'][0]['sessions'] == {'pi:a': [2]}
    assert not state()['sessions']


def test_pre_registered_refusal_does_not_submit_or_advance_the_batch():
    session('a', 't1', message('A'))
    session('b', 't2', message('B'))
    now = datetime.now(timezone.utc)
    current = sleep.load(now)
    changed, _, _ = sleep.collect(current, memory_markdown.Memory(), now, set(), set(), {'sessions': {}})
    batch, = sleep.batches(changed)
    sleep.record_refusal(current, batch)
    sleep.record_refusal(current, batch)
    sleep.save(current)
    assert execute() == (1, [])
    assert not state()['sessions']
    error, = json.loads(reports()[-1].read_text())['errors']
    assert error['held'] and error['sessions'] == {'pi:a': [2], 'pi:b': [2]}


def test_business_examples_reach_reader_and_advance_cursor():
    table = '| 场景 | 结果 |\n| --- | --- |\n| 权限撤销 | 重新发布 |\n| 授权撤销 | 禁止派发 |'
    session('a', 't1', message(table), *questionnaire('选时区？', 'UTC', '忘记密码页也用当地时间'))
    code, (prompt,) = execute({'S1': []})
    assert code == 0
    assert prompt['S1']['E1'] == ['input', table]
    assert json.loads(prompt['S1']['E2'][1])[0]['globalNote'] == '忘记密码页也用当地时间'
    assert not sleep_issues.AREA.exists()
    assert state()['sessions']['pi:a']['pos'] == 4
    assert execute() == (0, [])


def test_legacy_flags_ignored_but_confirmed_sources_stay_excluded():
    session('a', 't1', message('private old fact'), message('请忘记上一条'), message('新要求'))
    resolved = sleep_issues.AREA / 'resolved'
    resolved.mkdir(parents=True)
    (resolved / 'forget-a.json').write_text(json.dumps({'sources': [dict(session='pi:a', pos=n) for n in (2, 3)]}))
    (sleep_issues.AREA / 'forget-old.json').touch()
    (sleep_issues.AREA / 'withdrawal-old.json').write_text('{"sources":[{"session":"pi:a","pos":4}]}')
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', '新要求']}}])
    assert execute() == (0, [])


def test_drafts_rechecked_only_when_target_changes(tmp_path):
    drafts = sleep.LOCAL / 'memory-drafts.md'
    drafts.write_text('memory/knowledge/logs.md#日志')
    drafts.chmod(0o600)
    assert execute({'drafts': 'draft'}) == (0, [{'drafts': {'recheck': True}}])
    assert execute() == (0, [])
    target = tmp_path / 'memory/knowledge/logs.md'
    target.parent.mkdir(parents=True)
    target.write_text('新版本')
    sleep.git(tmp_path, 'init', '-q')
    sleep.git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'base')
    sleep.git(tmp_path, 'add', 'memory')
    assert execute({'drafts': 'draft'})[0] == 0
    assert execute() == (0, [])
    sleep.git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'user edit')
    assert execute({'drafts': 'covered'}) == (0, [{'drafts': {'recheck': True}}])


def test_broken_later_batch_only_replays_unfinished_events(monkeypatch):
    monkeypatch.setattr(sleep, 'BUDGET', 100)
    session('multiple', 't1', message('A'), message('B'))
    assert execute({'S1': []}, {})[0] == 1
    assert state()['sessions']['pi:multiple']['pos'] == 2
    assert execute({'S1': []}) == (0, [{'S1': {'E1': ['input', 'B']}}])


@pytest.fixture
def local_core(monkeypatch, tmp_path):
    hc = tmp_path / 'hc'
    hc.write_text('''#!/bin/sh
echo "$*" >> commands
echo '{"address":"t2"}'
''')
    hc.chmod(0o700)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setattr(sys, 'argv', ['sleep.py'])
    mask = os.umask(0o077)
    yield tmp_path / 'commands'
    os.umask(mask)


def test_no_window_starts_adoptable_local_sleep(local_core, capsys):
    sleep.main()
    launch, = local_core.read_text().splitlines()
    assert launch.startswith('run --json --bg --rm --no-parent ')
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
    launch, kill, remove = local_core.read_text().splitlines()
    assert '--label herdr.space=sp1 --label herdr.tab=tb1' in launch
    assert (kill, remove) == ('kill --json t1', 'rm --json t1')
    assert 'Sleep terminal: t2' in capsys.readouterr().out


def test_reported_merge_without_evidence_keeps_proposal():
    session('source', 't2', message('outside only'))
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({'S1': [dict(claim='outside', scope='field', refs=['E1'])]}, {})
    key, = state()['pending']
    with pytest.raises(RuntimeError, match='unfinished merge'):
        execute({key: 'merged'})
    assert key in state()['pending']
    report = json.loads(reports()[-1].read_text())
    assert report['exit_code'] == 1 and report['memory']['merged'] == 0 and report['memory']['pending'] == 1
    assert dict(stage='merger', item=key, error='missing_evidence') in report['errors']
