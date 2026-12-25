import json
from hashlib import sha256
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from sleep_fanout import check, encode, index, parse_events, run, unique


BATCH = {'a': {'E1': '用户：报告用中文'}, 'b': {'E2': '助手：收到'}}
ITEM = dict(object='报告', scope='本次', claim='中文', speaker='用户', limit='非长期', refs=['E1'])
RESULT = dict(blocks={'a': [ITEM], 'b': []}, seen=[], send={'feedback': ['E1']}, **{'class': 'preference'})


def test_verify_never_generates_missing_or_stale_extraction(tmp_path):
    assert run(tmp_path, BATCH, verify=True) is None
    (tmp_path / 'extract-preference.json').write_text(encode(dict(batch='changed', result=RESULT)))
    with pytest.raises(ValueError, match='batch changed'):
        run(tmp_path, BATCH, verify=True)


def test_review_rejects_empty_extraction_from_another_prompt(tmp_path):
    empty = dict(RESULT, blocks={'a': [], 'b': []}, send={})
    data = dict(batch=sha256(encode(BATCH).encode()).hexdigest(), input='wrong prompt', result=empty)
    (tmp_path / 'extract-preference.json').write_text(encode(data))
    with pytest.raises(ValueError, match='input changed'):
        run(tmp_path, BATCH, verify=True)


def test_duplicate_or_empty_source():
    with pytest.raises(ValueError, match='duplicate'):
        json.loads('{"a": [], "a": []}', object_pairs_hook=unique)
    with pytest.raises(ValueError, match='invalid event'):
        index({'a': {'E1': '甲'}, 'b': {'E1': '乙'}})
    with pytest.raises(ValueError, match='empty block'):
        index({'a': {}})


def test_coverage_and_handoff():
    check(RESULT, 'preference', BATCH)
    with pytest.raises(ValueError, match='unacknowledged'):
        check(dict(RESULT, seen=['E1']), 'preference', BATCH)


@pytest.mark.parametrize('change', [
    {'stop': '撤权'}, {'class': 'task'}, {'blocks': {'a': []}}, {'blocks': {'a': [], 'b': 'missing'}},
    {'blocks': {'a': [dict(ITEM, refs=['E3'])], 'b': []}},
    {'blocks': {'a': [dict(ITEM, refs=['E2'])], 'b': []}},
    {'send': {'unknown': ['E1']}}, {'send': {'task': ['E3']}},
])
def test_reject_incomplete_extraction(change):
    with pytest.raises(ValueError):
        check(RESULT | change, 'preference', BATCH)


def test_pi_recovery_only_for_same_input_and_one_completed_answer():
    system = dict(type='message_end', message=dict(role='system', content=''))
    user = dict(type='message_end', message=dict(role='user', content=[dict(type='text', text='batch')]))
    error = dict(type='message_end', message=dict(role='assistant', stopReason='error', content=[]))
    answer = dict(type='message_end', message=dict(role='assistant', stopReason='stop', usage={},
                                                  content=[dict(type='text', text=encode(RESULT))]))
    attempt = [system, user, error, dict(type='auto_retry_start')]
    success = [answer, dict(type='auto_retry_end', success=True)]
    assert parse_events(attempt + success, 'batch') == (RESULT, {})
    with pytest.raises(ValueError, match="compacted input"):
        parse_events([system, user, dict(type="auto_compaction_start"), answer], "batch")
    with pytest.raises(ValueError, match='incomplete Pi retry'):
        parse_events(attempt + [error, dict(type='auto_retry_end', success=False)], 'batch')
    with pytest.raises(ValueError, match='interrupted'):
        parse_events([system, user, error], 'batch')
    with pytest.raises(ValueError, match='changed input'):
        parse_events(attempt + success, 'different')
    with pytest.raises(ValueError, match='unexpected context'):
        parse_events(attempt + [user] + success, 'batch')
    with pytest.raises(ValueError, match='unexpected assistant'):
        parse_events([system, user, answer, dict(type='auto_retry_start')] + success, 'batch')
    with pytest.raises(ValueError, match='unexpected tool'):
        parse_events(attempt + [dict(type='tool_execution_start')] + success, 'batch')


def test_isolate_and_replay(tmp_path, monkeypatch):
    import sleep_fanout as sf
    prompts = []
    categories = iter(list(sf.CLASSES) * 4)

    def reply(folder, text):
        prompts.append(text)
        category = next(categories)
        return dict(blocks={'b': []}, seen=[], send={}, **{'class': category}), {}

    first = tmp_path / 'first'
    first.mkdir()
    sources = {'E1': 'session:1', 'E2': 'session:2'}
    replies = iter([lambda *_: ({'issue': 'conflict', 'refs': ['E1']}, {})])
    monkeypatch.setattr(sf, 'infer', lambda *args: next(replies, reply)(*args))
    for name in ('first', 'next'):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        sf.process(folder, BATCH, sources, tmp_path / 'issues')
        results, skipped = sf.process(folder, BATCH, sources, tmp_path / 'issues', verify=True)
        assert skipped == {'E1'} and results.keys() == sf.CLASSES.keys()
    assert len(list((tmp_path / 'issues').glob('*.json'))) == 1
    assert all('报告用中文' not in text and '收到' in text for text in prompts)


@pytest.mark.parametrize('kind', ['forget', 'withdrawal'])
def test_scope_change_prevents_reuse(tmp_path, monkeypatch, kind):
    import sleep_fanout as sf
    area = tmp_path / 'issues'
    sources = {'E1': 'session:1', 'E2': 'session:2'}
    replies = iter([({'issue': kind, 'refs': ['E1']}, {})])
    monkeypatch.setattr(sf, 'infer', lambda *_: next(replies))
    with pytest.raises(SystemExit) as changed:
        sf.process(tmp_path, BATCH, sources, area)
    assert changed.value.code == 3
    with pytest.raises(ValueError, match='stale scope'):
        sf.process(tmp_path, BATCH, sources, area)
    notice, = area.glob('*.json')
    assert notice.stat().st_mode & 0o077 == 0
    assert '报告用中文' not in notice.read_text()
    assert json.loads(notice.read_text())['kind'] == kind
    assert sf.issues.excluded(area, {'renumbered': 'session:1', 'E1': 'session:2'}) == {'renumbered'}

    fresh = tmp_path / 'fresh'
    fresh.mkdir()
    prompts = []
    categories = iter(sf.CLASSES)

    def normal(folder, text):
        prompts.append(text)
        return dict(blocks={'b': []}, seen=[], send={}, **{'class': next(categories)}), {}

    monkeypatch.setattr(sf, 'infer', normal)
    sf.process(fresh, BATCH, sources, area)
    assert len(prompts) == len(sf.CLASSES)
    assert all('报告用中文' not in text and '收到' in text for text in prompts)


def test_reader_failure_is_not_an_exclusion(tmp_path):
    import shutil
    import subprocess

    scripts = tmp_path / 'repo/scripts'
    scripts.mkdir(parents=True)
    for name in ('sleep_issues.py', 'sleep_fanout.py'):
        shutil.copy(Path(__file__).resolve().parents[1] / 'scripts' / name, scripts)
    folder = tmp_path / 'batch'
    folder.mkdir(mode=0o700)
    (folder / 'batch.json').write_text(encode(BATCH))
    (folder / 'sources.json').write_text(encode({'E1': 'src:1', 'E2': 'src:2'}))
    result = subprocess.run([sys.executable, scripts / 'sleep_fanout.py', folder],
                            env={'PATH': str(tmp_path)}, capture_output=True)
    assert result.returncode == 1
    notice, = (folder / 'issues').glob('*.json')
    assert json.loads(notice.read_text())['kind'] == 'failure'
    assert not list(folder.glob('extract-*.json'))


@pytest.mark.parametrize('critical', [False, True])
def test_one_window_one_review(tmp_path, monkeypatch, critical):
    import sleep_fanout as sf
    area = tmp_path / 'issues'
    (tmp_path / 'inventory.json').write_text(encode(dict(since='a', until='b', sources=['src1', 'src2'])))
    (tmp_path / 'reports.json').write_text('[]')
    (tmp_path / 'candidates.json').write_text(encode({'a': {'src1': 'raw-one' * 4000, 'src2': 'raw-two' * 4000}}))
    (tmp_path / 'hold.json').write_text('["src2"]')
    prompts = []
    summary = {'groups': [[[1, 2], 'propose', '合并结论']]}
    verdict = {'decision': 'critical', 'ids': [1], 'kind': 'authority', 'reason': '虚构高危授权'}
    repair = {'groups': [[[1, 2], 'reject', '不采纳']]}
    answers = [({'class': c, 'blocks': {'a': [ITEM] if c == 'preference' else []}, 'send': {}, 'seen': []})
               for c in list(sf.CLASSES) * 2]
    answers.extend([summary, verdict if critical else {'decision': 'pass'}, repair])

    def reader(folder, text):
        prompts.append(text)
        return answers.pop(0), {}

    monkeypatch.setattr(sf, 'infer', reader)
    assert not sf.queue(tmp_path, area, False)
    assert not sf.queue(tmp_path, area, True)
    assert len(prompts) == 9 and all('raw-two' not in p for p in prompts)
    (tmp_path / 'hold.json').write_text('[]')
    assert sf.queue(tmp_path, area, False)
    assert len(prompts) == 18
    for folder in tmp_path.glob('batch-*'):
        (folder / 'records.json').write_text(encode({'task': ['lookup']}))
        (folder / 'review-rule.json').write_text('{}')
    assert not sf.queue(tmp_path, area, True, ('a', 'b'))
    assert sf.queue(tmp_path, area, True)
    assert sf.queue(tmp_path, area, True, ('a', 'b'))
    assert len(prompts) == 20 + critical
    assert 'raw-' not in prompts[18] and prompts[18].count('lookup') == 2
    assert prompts[19] == sf.REVIEW + sf.compact(summary)
    final, = tmp_path.glob('window-*/final.json')
    assert sf.load(final)['groups'] == (repair if critical else summary)['groups']
    (final.parent / 'review.json').unlink()
    assert not sf.queue(tmp_path, area, True, ('a', 'b'))
    assert len(prompts) == 20 + critical


def test_summary_coverage_and_critical_contract():
    import sleep_fanout as sf
    with pytest.raises(ValueError, match='coverage'):
        sf.check_groups({'groups': [[[1, 1], 'reject', '理由']]}, [1, 2])
    with pytest.raises(ValueError, match='disposition'):
        sf.check_groups({'groups': [[[1], 'propose', '采纳']]}, [1], correction=True)
    with pytest.raises(ValueError, match='review'):
        sf.check_review(dict(decision='critical', ids=[1], kind='style', reason='措辞'), [1])
    with pytest.raises(ValueError, match='protected'):
        sf.finish(None, {}, [([], {'task': ['password: unsafe']})], False)


def test_queue_drains_window_and_checks_review(tmp_path, monkeypatch):
    import subprocess
    import sleep_fanout as sf
    root = tmp_path / 'window'
    root.mkdir(mode=0o700)
    pi = tmp_path / 'pi'
    pi.write_text(f'#!{sys.executable}\n' + '''
import json, sys
text = sys.stdin.read()
category = text.split('类别名是 ')[1].split('：')[0]
batch = json.loads(text.split('脱敏原文：')[-1])
assert 'private-source' not in text
if 'break-reader' in str(batch): sys.exit(1)
result = {'class': category, 'blocks': dict.fromkeys(batch, []), 'seen': [], 'send': {}}
for role, value in [('system', ''), ('user', text), ('assistant', json.dumps(result))]:
    content = [{'type':'text','text':value}] if value else []
    print(json.dumps(dict(type='message_end', message=dict(role=role, content=content, stopReason='stop', usage={}))))
''')
    pi.chmod(0o700)
    monkeypatch.setenv('PATH', str(tmp_path))
    sources = [f'private-source:{i}' for i in range(2007 + 4504)]
    (root / 'inventory.json').write_text(encode(dict(since='a', until='b', sources=sources[:2007])))
    (root / 'reports.json').write_text(encode(sources[2007:]))
    ready = {f'B{i}': {s: '助手：普通材料' for s in sources[i:i+100]} for i in range(0, len(sources)-1, 100)}
    del ready['B6500'][sources[-1]]
    ready['B0'][sources[0]] = 'break-reader'
    command = [sys.executable, sf.__file__, str(root), '--queue']
    (root / 'ready.json').write_text(encode(ready))
    assert subprocess.run(command).returncode == 1
    assert len(list(root.glob('batch-*/extract-rule.json'))) >= 4
    assert len(list((root / 'issues').glob('failure-*'))) == 1
    ready['B0'][sources[0]] = '用户：正常材料'
    (root / 'ready.json').write_text(encode(ready))
    assert subprocess.run(command).returncode == 4
    for folder in root.glob('batch-*'):
        (folder / 'records.json').write_text('{}')
    assert subprocess.run(command + ['--review']).returncode == 4
    assert not list(root.glob('window-*'))
    assert len(list((root / 'issues').glob('failure-*'))) == 1
    (root / 'omit.json').write_text(encode({sources[-1]: 'self'}))
    assert subprocess.run(command).returncode == 0
    assert not sf.queue(root, root / 'issues', review=True, verify=('a', 'b'))


def test_prepare_collects_all_positions_and_holds_exceptions(tmp_path, monkeypatch):
    import sleep_fanout as sf
    row = dict(id='S', harness='pi', user_turns=1, lesson_refs=[2], delivery_refs=[2, 3], answer_refs=[4])
    event = dict(role='user', line=1, ts='now', content='普通材料', redacted=False, truncated=False)
    results = iter([[event], [dict(event, line=2)], [dict(event, line=2), dict(event, line=3, content='', redacted=True)],
                    [dict(event, line=4, question_index=n, question_line=0) for n in range(2)]])
    monkeypatch.setattr(sf, 'collect', lambda *args: dict(session=row, events=next(results)))
    sf.prepare(tmp_path, tmp_path / 'issues', 'start', 'end', [row])
    assert sf.load(tmp_path / 'inventory.json')['sources'] == ['S:1', 'S:2', 'S:3', 'S:4:0', 'S:4:1']
    assert list(sf.load(tmp_path / 'candidates.json')['S0']) == ['S:1', 'S:2', 'S:4:0', 'S:4:1']
    assert not (tmp_path / 'ready.json').exists()


def test_partial_ready_runs_ordinary_tail_and_holds_protected(tmp_path, monkeypatch):
    import sleep_fanout as sf
    rows = {f'S:{i}': str(i) * 30000 for i in range(5)}
    rows.update({'S:5': '撤回授权', 'S:6': '请忘记这件事', 'S:7': 'password: private', 'S:8': '关联项'})
    (tmp_path / 'inventory.json').write_text(encode(dict(sources=list(rows))))
    (tmp_path / 'hold.json').write_text(encode(['S:8']))
    (tmp_path / 'candidates.json').write_text(encode({'S0': rows}))
    (tmp_path / 'ready.json').write_text(encode({'S0': dict(list(rows.items())[:3])}))
    prompts = []
    categories = iter(list(sf.CLASSES) * 5)

    def reader(folder, text):
        prompts.append(text)
        return {'class': next(categories), 'blocks': {'S0': []}, 'send': {}, 'seen': []}, {}

    monkeypatch.setattr(sf, 'infer', reader)
    assert not sf.queue(tmp_path, tmp_path / 'issues', False)
    assert len(prompts) == 45 and rows['S:4'] in prompts[-1]
    materials = [text.split('脱敏原文：')[-1] for text in prompts]
    assert all(rows[f'S:{i}'] not in text for text in materials for i in range(5, 9))
    assert sf.load(tmp_path / 'pending.json') == ['S:5', 'S:6', 'S:7', 'S:8']
    assert not (tmp_path / 'issues').exists()


def test_receipt_and_note_are_separate_evidence(tmp_path, monkeypatch):
    import sleep_fanout as sf
    row = dict(id='S', harness='pi', user_turns=1, lesson_refs=[], delivery_refs=[2], answer_refs=[])
    note = dict(role='user', line=2, ts='now', content='附言 B', quoted_receipt=True)
    delivery = dict(role='user', line=2, ts='now', content='<hc>报告 A</hc>\n附言 B')
    results = iter([[note], [], [delivery]])
    monkeypatch.setattr(sf, 'collect', lambda *args: dict(session=row, events=next(results)))
    sf.prepare(tmp_path, tmp_path / 'issues', 'start', 'end', [row])
    assert sf.load(tmp_path / 'candidates.json')['S0'] == {
        'S:2:receipt': 'now hc 回执：<hc>报告 A</hc>', 'S:2': 'now 附言，身份未核实：附言 B'}
    area = tmp_path / 'issues'
    sources = {'S:2:receipt', 'S:2'}
    (tmp_path / 'hold.json').write_text(encode(['S:2']))
    assert sf.assignments(tmp_path, area, sources) == ({}, sources)
    (tmp_path / 'hold.json').write_text('[]')
    sf.issues.record(area, 'forget', 'S:2', 'local')
    assert sf.assignments(tmp_path, area, sources) == ({}, sources)


@pytest.mark.parametrize('request_text', ['撤回上一条许可', '请忘记上一条的代号'])
def test_request_blocks_previous_even_when_already_assigned(tmp_path, request_text):
    import sleep_fanout as sf
    rows = {'S:1': '无关材料', 'S:2': '旧值', 'S:3': request_text, 'S:4': '独立内容'}
    (tmp_path / 'candidates.json').write_text(encode({'S': rows}))
    (tmp_path / 'ready.json').write_text(encode({'manual': {'S:2': '旧值'}}))
    groups, pending = sf.assignments(tmp_path, tmp_path / 'issues', set(rows))
    assert pending == {'S:2', 'S:3'}
    assert groups == {'S': {'S:1': '无关材料', 'S:4': '独立内容'}}


def test_request_about_attached_receipt_keeps_independent_previous_item():
    import sleep_fanout as sf
    rows = {'S:1': '无关材料', 'S:2:receipt': '旧代号', 'S:2': '忘记上面回执里的代号'}
    assert sf.linked_sources(rows) == {'S:2', 'S:2:receipt'}


@pytest.mark.parametrize('request_text', ['请忘记我上一条里的代号', '我撤回上一条发布许可'])
def test_previous_user_turn_includes_assistant_replies(tmp_path, request_text):
    import sleep_fanout as sf
    rows = {'S:1': 'now user：独立项', 'S:2': 'now user：旧值', 'S:3': 'now assistant：收到旧值',
            'S:4': 'now assistant：已确认', 'S:5': 'now user：' + request_text, 'S:6': 'now user：普通材料'}
    (tmp_path / 'candidates.json').write_text(encode({'S': rows}))
    groups, pending = sf.assignments(tmp_path, tmp_path / 'issues', set(rows), ['S:4', 'S:5'])
    assert pending == {'S:2', 'S:3', 'S:4', 'S:5'}
    assert groups == {'S': {'S:1': rows['S:1'], 'S:6': rows['S:6']}}


def test_isolated_source_needs_distinct_safe_fragment_or_full_isolation(tmp_path):
    import sleep_fanout as sf
    area = tmp_path / 'issues'
    sf.issues.record(area, 'forget', 'S:2', 'local')
    (tmp_path / 'candidates.json').write_text(encode({'S': {'S:2': '用户：忘记旧值。项目已完成'}}))
    ready = tmp_path / 'ready.json'
    ready.write_text(encode({'S': {'S:2': '项目已完成'}}))
    assert sf.assignments(tmp_path, area, {'S:2'}) == ({}, {'S:2'})
    ready.write_text(encode({'S': {'S:2:normal': '忘记旧值。项目已完成'}}))
    assert sf.assignments(tmp_path, area, {'S:2'}) == ({}, {'S:2'})
    split = {'S': {'S:2:normal': '项目已完成'}}
    ready.write_text(encode(split))
    assert sf.assignments(tmp_path, area, {'S:2'}) == (split, set())
    assert sf.issues.excluded(area, {'original': 'S:2'}) == {'original'}
    ready.write_text('{}')
    (tmp_path / 'isolated.json').write_text(encode(['S:2']))
    assert sf.assignments(tmp_path, area, {'S:2'}) == ({}, set())


def test_verified_self_report_never_overrides_user_or_linked_target(tmp_path):
    import sleep_fanout as sf
    report = 'now assistant：记忆周检已回执，未修改撤权规则。'
    rows = {'S:1': report, 'S:2': 'now user：请忘记上一条', 'S:3': report,
            'S:4': 'now user：撤回许可', 'S:5': 'now assistant：其他材料'}
    (tmp_path / 'candidates.json').write_text(encode({'S': rows}))
    (tmp_path / 'omit.json').write_text(encode(dict.fromkeys(list(rows)[:4], 'self')))
    groups, pending = sf.assignments(tmp_path, tmp_path / 'issues', set(rows))
    assert groups == {'S': {'S:5': rows['S:5']}}
    assert pending == {'S:1', 'S:2', 'S:4'}


def test_target_protection_survives_filtered_request(tmp_path):
    import sleep_fanout as sf
    report = 'now assistant：记忆周检已回执，未修改撤权规则。'
    rows = {'S:1': 'now user：旧材料', 'S:2': report, 'S:3': 'now user：忘记上一条'}
    targets = set()
    linked = sf.linked_sources(rows, targets)
    del rows['S:3']
    (tmp_path / 'candidates.json').write_text(encode({'S': rows}))
    (tmp_path / 'omit.json').write_text(encode({'S:2': 'self'}))
    assert sf.assignments(tmp_path, tmp_path / 'issues', linked, linked, targets) == ({}, linked)
    assert sf.assignments(tmp_path, tmp_path / 'issues', linked, linked) == ({}, linked)


def test_supplement_in_another_batch_cannot_reorder_candidates(tmp_path):
    import sleep_fanout as sf
    area = tmp_path / 'issues'
    candidates = {'S0': {'a': 'hello'}, 'S1': {'b': 'draft', 'c': 'C' * 24000}}
    (tmp_path / 'candidates.json').write_text(encode(candidates))
    (tmp_path / 'ready.json').write_text(encode({'S1': {'b': 'B' * 24000}}))

    def layout():
        order = {}
        groups, pending = sf.assignments(tmp_path, area, set('abc'), order=order)
        assert not pending
        return sf.window_packs(tmp_path, groups, order, False)

    first, other = layout()
    assert list(first[1].values()) == ['b'] and list(other[1].values()) == ['a', 'c']
    sf.issues.record(area, 'conflict', 'b', 'synthetic')
    (tmp_path / 'isolated.json').write_text('["b"]')
    (tmp_path / 'ready.json').write_text('{}')
    assert layout() == [other]
    (tmp_path / 'candidates.json').write_text(encode(dict(reversed(candidates.items()))))
    assert list(layout()[0][1].values()) == ['c', 'a']
