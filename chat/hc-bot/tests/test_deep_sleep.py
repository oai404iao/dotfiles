import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import deep_sleep as ds


@pytest.fixture
def tree(tmp_path):
    for path in ('AGENTS.md', 'memory.md', 'bots/_shared/protocol.md', 'bots/_shared/pstack.md',
                 'bots/x/SOUL.md', 'bots/x/MEMORY.md', '.agents/skills/x/tool.py'):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('text')
    (tmp_path / 'memory').mkdir()
    (tmp_path / 'memory/new.md').write_text('## A\nonly A\n## B\nexcept B\n')
    (tmp_path / 'memory/old.md').symlink_to('new.md')
    (tmp_path / 'memory.md').write_text('[entry](memory/old.md#b)')
    return tmp_path


@pytest.mark.skipif(os.geteuid() == 0, reason='root bypasses directory read permissions')
@pytest.mark.parametrize('directory,page', [('memory/project', 'old.md'), ('.agents/skills/x', 'tool.py'),
                                            ('bots/x', 'SOUL.md')])
def test_unlistable_directory_stops_inventory(tree, directory, page):
    folder = tree / directory
    folder.mkdir(exist_ok=True)
    (folder / page).write_text('readable by known path')
    snapshot, _ = ds.inventory(tree, [])
    assert f'{directory}/{page}' in {loc[0] for loc in snapshot['locations'].values()}
    folder.chmod(0o100)
    assert (folder / page).read_text() == 'readable by known path'
    with pytest.raises(PermissionError):
        ds.inventory(tree, [])
    folder.chmod(0o700)


def test_disk_links_and_untracked_version(tree):
    (tree / '.local/tasks').mkdir(parents=True)
    (tree / '.local/tasks/private').write_text('not for weekly review')
    (tree / 'memory/active-tasks').symlink_to('../.local/tasks')
    snap, blocks = ds.inventory(tree, [dict(name='x')])
    assert snap['aliases'] == {'memory/old.md': 'memory/new.md', 'memory/active-tasks': '.local/tasks'}
    assert 'not for weekly review' not in blocks.values()
    assert snap['links'] == [['memory.md', 1, 'memory/new.md', 'b']]
    assert ''.join(blocks.values()).count('except B') == 1
    ds.execute(tree, snap, blocks, 'scan', None)
    (tree / 'memory/new.md').write_text('## B\nincluding B')
    with pytest.raises(ValueError, match='changed'):
        ds.execute(tree, *ds.inventory(tree, [dict(name='x')]), 'run', None)
    (tree / 'memory/new.md').write_text('## C')
    with pytest.raises(ValueError, match='anchor'):
        ds.inventory(tree, [])


BLOCKS = {'B1': 'alpha: keep', 'B2': 'beta: except'}
GROUP = dict(question='what?', refs=list(BLOCKS), rule=False)
PLAN = dict(scope='v1', groups=[GROUP], mask={'B1': [[0, 5, 'A']], 'B2': [[0, 4, 'B']]})
ROW = dict(object='x', question='q', scope='s', answer='a', limit='l', findings=[])
READ = dict.fromkeys(BLOCKS, ROW)
AUDIT = dict(blocks=dict.fromkeys(BLOCKS, 'checked'), items={}, missed=[])


def test_unassigned():
    with pytest.raises(ValueError, match='unassigned'):
        ds.prepare(BLOCKS, dict(PLAN, groups=[dict(GROUP, refs=['B1'])]))


def test_interruption_blind_review_and_cross_check(tmp_path, monkeypatch, capsys):
    prompts = []
    replies = iter([READ, {}, READ, READ, AUDIT, READ, READ, READ, AUDIT])

    def infer(folder, text):
        prompts.append(text)
        return next(replies), {}

    monkeypatch.setattr(ds, 'infer', infer)
    snapshot = {'v': 1}
    plan = dict(PLAN, inventory=ds.digest(snapshot))
    ds.save(tmp_path / 'plan.json', plan)

    def run(action, approval=None):
        ds.execute(tmp_path, snapshot, BLOCKS, action, approval)
        return capsys.readouterr().out.strip()

    run('scan')
    token = run('preview')
    with pytest.raises(ValueError, match='missing'):
        run('run', token)
    base = run('run', token)
    assert len(prompts) == 5
    assert all('alpha' not in text and 'beta' not in text for text in prompts)
    assert len({text.split('同批脱敏原文：')[1] for text in prompts}) == 1
    assert '各路答卷' not in prompts[3] and '各路答卷' in prompts[4]
    ds.save(tmp_path / 'cross.json', dict(base=base, reason='same action', groups=[dict(GROUP, question='alias?')]))
    cross = run('cross-preview')
    with pytest.raises(FileNotFoundError):
        run('check', cross)
    run('cross-run', cross)
    assert '1 comparison' in run('check', cross)
    assert len(prompts) == 9 and 'B: except' in prompts[-1]
    ds.save(tmp_path / 'cross-preview.json', [])
    with pytest.raises(ValueError, match='preview'):
        run('check', cross)
    ds.save(tmp_path / 'plan.json', dict(plan, scope='v2'))
    with pytest.raises(ValueError, match='preview'):
        run('run', token)
    with pytest.raises(FileNotFoundError):
        run('check', cross)


@pytest.mark.parametrize('review', [AUDIT, dict(AUDIT, missed=['B1']),
    dict(AUDIT, items={'blind:B1:0': dict(decision='propose', support='s', limit='l')})])
def test_missing_decision_new_or_self_approved(tmp_path, monkeypatch, review):
    blind = dict(READ, B1=dict(ROW, findings=[dict(refs=['B1'], change='new')]))
    replies = iter([READ, READ, blind, review])
    monkeypatch.setattr(ds, 'infer', lambda *_: (next(replies), {}))
    with pytest.raises(ValueError, match='missing|re-propose|self-approved'):
        ds.read_batch(tmp_path, ds.prepare(BLOCKS, PLAN)[0], 'v')
    assert not list(tmp_path.glob('review-*'))


def test_stop_prevents_further_reads(tmp_path, monkeypatch):
    replies = iter([({'stop': 'B1 conflict'}, {})])
    monkeypatch.setattr(ds, 'infer', lambda *_: next(replies))
    with pytest.raises(ValueError, match='stopped'):
        ds.read_batch(tmp_path, ds.prepare(BLOCKS, PLAN)[0], 'v')
    with pytest.raises(ValueError, match='stopped round'):
        ds.execute(tmp_path, {}, BLOCKS, 'run', 'v')
