from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from memory_write import read_version, write_drafts, write_journal, write_topic


BASE = b'---\ntype: infrastructure\nkeywords: [Blue]\n---\n# Blue\nOld\nKeep\n'
NEW = BASE.replace(b'Old', b'New (S18)')


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, *args])


@pytest.fixture
def topic(tmp_path):
    path = tmp_path / 'memory/infrastructure/blue.md'
    path.parent.mkdir(parents=True)
    path.write_bytes(BASE)
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'add', '.')
    git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture')
    return path


def test_correct_once(tmp_path, topic):
    staged = BASE + b'Staged\n'
    topic.write_bytes(staged)
    git(tmp_path, 'add', topic)
    expected = sha256(staged).hexdigest()
    candidate = NEW + b'Staged\n'
    assert write_topic(tmp_path, topic, expected, candidate, night=False)
    inode = topic.stat().st_ino
    assert not write_topic(tmp_path, topic, sha256(candidate).hexdigest(), candidate, night=False)
    assert topic.stat().st_ino == inode
    with pytest.raises(ValueError, match='snapshot'):
        write_topic(tmp_path, topic, expected, staged, night=False)
    assert topic.read_bytes() == candidate
    assert git(tmp_path, 'show', ':memory/infrastructure/blue.md') == staged


def test_topic_validation(tmp_path, topic):
    expected = sha256(BASE).hexdigest()
    with pytest.raises(ValueError, match='frontmatter keys'):
        write_topic(tmp_path, topic, expected, BASE.replace(b'type:', b'source: S17\ntype:'), night=False)
    with pytest.raises(ValueError, match='keywords'):
        write_topic(tmp_path, topic, expected, BASE.replace(b'[Blue]', b'[123]'), night=False)
    with pytest.raises(ValueError, match='duplicate YAML key'):
        write_topic(tmp_path, topic, expected, BASE.replace(b'type:', b'type: old\ntype:'), night=False)


def test_night_rejects_root(tmp_path, topic):
    with pytest.raises(ValueError, match='night cannot edit'):
        read_version(tmp_path, tmp_path / 'memory.md', 'night')


def test_night_local_edit(tmp_path, topic):
    dirty = BASE.replace(b'Keep', b'Mine')
    topic.write_bytes(dirty)
    version, original = read_version(tmp_path, topic, 'night')
    assert original == dirty
    with pytest.raises(ValueError, match='overlap'):
        write_topic(tmp_path, topic, version, NEW, night=True)
    edited = dirty.replace(b'Old', b'Updated')
    assert write_topic(tmp_path, topic, version, edited, night=True)
    with pytest.raises(ValueError, match='snapshot'):
        write_topic(tmp_path, topic, version, BASE, night=True)
    assert topic.read_bytes() == edited
    assert git(tmp_path, 'show', ':memory/infrastructure/blue.md') == BASE


def test_night_append_and_stage(tmp_path, topic):
    for line in (b'Alias\n', b'More\n'):
        version, original = read_version(tmp_path, topic, 'night')
        assert write_topic(tmp_path, topic, version, original + line, night=True)
    version, original = read_version(tmp_path, topic, 'night')
    git(tmp_path, 'add', topic)
    with pytest.raises(ValueError, match='staged'):
        write_topic(tmp_path, topic, version, BASE, night=True)
    assert topic.read_bytes() == git(tmp_path, 'show', ':memory/infrastructure/blue.md') == original


def test_deleted_line_conflict(tmp_path, topic):
    topic.write_bytes(BASE.replace(b'Old\n', b''))
    version, _ = read_version(tmp_path, topic, 'night')
    with pytest.raises(ValueError, match='overlap'):
        write_topic(tmp_path, topic, version, NEW, night=True)


def test_night_preserves_deletion_next_to_rewrite(tmp_path, topic):
    dirty = BASE.replace(b'Old\nKeep\n', b'User\n')
    topic.write_bytes(dirty)
    version, _ = read_version(tmp_path, topic, 'night')
    with pytest.raises(ValueError, match='overlap'):
        write_topic(tmp_path, topic, version, dirty + b'Keep\n', night=True)
    assert topic.read_bytes() == dirty
    edited = dirty.replace(b'# Blue', b'# Updated') + b'Independent\n'
    assert write_topic(tmp_path, topic, version, edited, night=True)
    assert topic.read_bytes() == edited


def test_new_project(tmp_path, topic):
    path = tmp_path / 'memory/projects/blue/index.md'
    project = BASE.replace(b'infrastructure', b'project')
    version, original = read_version(tmp_path, path, 'night')
    assert original is None
    with pytest.raises(ValueError, match='type'):
        write_topic(tmp_path, path, version, BASE, night=True)
    assert write_topic(tmp_path, path, version, project, night=True)
    with pytest.raises(ValueError):
        write_topic(tmp_path, path, version, project + b'Other\n', night=True)
    assert path.read_bytes() == project
    assert not git(tmp_path, 'ls-files', path)
    with pytest.raises(ValueError):
        read_version(tmp_path, topic.with_name('new.md'), 'night')
    git(tmp_path, 'add', path)
    git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'project')
    path.unlink()
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'night')
    git(tmp_path, 'add', path)
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'night')


def test_private_drafts(tmp_path, topic):
    path = tmp_path / '.local/memory-drafts.md'
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'drafts')
    (tmp_path / '.gitignore').write_text('/.local/\n')
    version, original = read_version(tmp_path, path, 'drafts')
    assert original is None
    assert write_drafts(tmp_path, path, version, b'One')
    assert path.stat().st_mode & 0o777 == 0o600
    assert git(tmp_path, 'check-ignore', '.local/memory-drafts.md')
    version, original = read_version(tmp_path, path, 'drafts')
    assert original == b'One'
    assert write_drafts(tmp_path, path, version, b'Two')
    with pytest.raises(ValueError, match='snapshot'):
        write_drafts(tmp_path, path, version, b'')
    assert path.read_bytes() == b'Two'
    path.chmod(0o644)
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'drafts')
    path.unlink()
    path.symlink_to(topic)
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'drafts')


def test_head_changed(tmp_path, topic):
    version, _ = read_version(tmp_path, topic, 'night')
    git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'advance')
    with pytest.raises(ValueError, match='snapshot'):
        write_topic(tmp_path, topic, version, NEW, night=True)
    assert topic.read_bytes() == BASE


def test_ambiguous_edit(tmp_path, topic):
    topic.write_bytes(BASE + b'Keep\n')
    version, _ = read_version(tmp_path, topic, 'night')
    with pytest.raises(ValueError, match='ambiguous'):
        write_topic(tmp_path, topic, version, BASE, night=True)


def test_drafts_tracked(tmp_path, topic):
    path = tmp_path / '.local/memory-drafts.md'
    (tmp_path / '.gitignore').write_text('/.local/\n')
    version, _ = read_version(tmp_path, path, 'drafts')
    write_drafts(tmp_path, path, version, b'One')
    version, _ = read_version(tmp_path, path, 'drafts')
    git(tmp_path, 'add', '-f', path)
    with pytest.raises(ValueError):
        write_drafts(tmp_path, path, version, b'Two')
    assert path.read_bytes() == b'One'


def test_manual_journal(tmp_path, topic):
    (tmp_path / '.gitignore').write_text('/.local/\n')
    path = tmp_path / '.local/journal/2026-12-17.md'
    version, _ = read_version(tmp_path, path, 'journal')
    entry = '# 2026-12-17（新加坡时间）\n\n## 取舍\n选择甲\n'.encode()
    assert write_journal(tmp_path, path, version, entry)
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    with pytest.raises(ValueError, match='snapshot'):
        write_journal(tmp_path, path, version, entry)
    with pytest.raises(ValueError):
        read_version(tmp_path, path, 'night')
    version, _ = read_version(tmp_path, path, 'journal')
    with pytest.raises(ValueError):
        write_journal(tmp_path, path, version, entry.replace('甲'.encode(), '乙'.encode()))
    with pytest.raises(ValueError, match='private reports'):
        write_journal(tmp_path, path, version, entry + '\n## 旧格式\n出处：S21\n'.encode())
    assert write_journal(tmp_path, path, version, entry + '\n## 纠正\n选择乙\n'.encode())


def test_night_ignores_legacy_flags_but_rechecks_explicit_withdrawals(tmp_path, topic):
    version, _ = read_version(tmp_path, topic, 'night')
    issues = tmp_path / '.local/sleep-issues'
    issues.mkdir()
    (issues / 'forget-1.json').touch()
    assert write_topic(tmp_path, topic, version, NEW, night=True)
    version, _ = read_version(tmp_path, topic, 'night')
    tasks = tmp_path / '.local/tasks'
    tasks.mkdir()
    (tasks / 'block.md').write_text('# 撤回待处理：Blue\n失效范围：部署\n')
    with pytest.raises(ValueError, match='snapshot'):
        write_topic(tmp_path, topic, version, BASE, night=True)
    assert topic.read_bytes() == NEW
