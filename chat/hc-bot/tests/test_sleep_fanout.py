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


def test_review_requires_complete_first_pass(tmp_path):
    with pytest.raises(FileNotFoundError):
        run(tmp_path, BATCH, {})
    (tmp_path / 'extract-preference.json').write_text(encode(dict(batch='changed', result=RESULT)))
    with pytest.raises(ValueError, match='batch changed'):
        run(tmp_path, BATCH, {})


def test_review_rejects_empty_extraction_from_another_prompt(tmp_path):
    empty = dict(RESULT, blocks={'a': [], 'b': []}, send={})
    data = dict(batch=sha256(encode(BATCH).encode()).hexdigest(), input='wrong prompt', result=empty)
    (tmp_path / 'extract-preference.json').write_text(encode(data))
    with pytest.raises(ValueError, match='input changed'):
        run(tmp_path, BATCH, {})


def test_duplicate_or_empty_source():
    with pytest.raises(ValueError, match='duplicate'):
        json.loads('{"a": [], "a": []}', object_pairs_hook=unique)
    with pytest.raises(ValueError, match='invalid event'):
        index({'a': {'E1': '甲'}, 'b': {'E1': '乙'}})
    with pytest.raises(ValueError, match='empty block'):
        index({'a': {}})


def test_coverage_and_handoff():
    check(RESULT, 'preference', BATCH, [], False)
    reviewed = dict(RESULT, seen=['E2'], send={}, blocks={'a': [dict(ITEM, decision='reject')], 'b': []})
    check(reviewed, 'preference', BATCH, ['E2'], True)
    with pytest.raises(ValueError, match='unacknowledged'):
        check(reviewed, 'preference', BATCH, ['E1'], True)
    with pytest.raises(ValueError, match='unresolved handoff'):
        check(dict(reviewed, send={'rule': ['E1']}), 'preference', BATCH, ['E2'], True)


@pytest.mark.parametrize('change', [
    {'stop': '撤权'}, {'class': 'task'}, {'blocks': {'a': []}}, {'blocks': {'a': [], 'b': 'missing'}},
    {'blocks': {'a': [dict(ITEM, refs=['E3'])], 'b': []}},
    {'blocks': {'a': [dict(ITEM, refs=['E2'])], 'b': []}},
    {'send': {'unknown': ['E1']}}, {'send': {'task': ['E3']}},
])
def test_reject_incomplete_extraction(change):
    with pytest.raises(ValueError):
        check(RESULT | change, 'preference', BATCH, [], False)


def test_pi_recovery_only_for_same_input_and_one_completed_answer():
    system = dict(type='message_end', message=dict(role='system', content=''))
    user = dict(type='message_end', message=dict(role='user', content=[dict(type='text', text='batch')]))
    error = dict(type='message_end', message=dict(role='assistant', stopReason='error', content=[]))
    answer = dict(type='message_end', message=dict(role='assistant', stopReason='stop', usage={},
                                                  content=[dict(type='text', text=encode(RESULT))]))
    attempt = [system, user, error, dict(type='auto_retry_start')]
    success = [answer, dict(type='auto_retry_end', success=True)]
    assert parse_events(attempt + success, 'batch') == (RESULT, {})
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
