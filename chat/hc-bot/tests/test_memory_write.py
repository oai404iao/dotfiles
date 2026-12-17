from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from memory_write import write_topic


BASE = b'---\ntype: service\nkeywords: [Blue]\nverified: null\nsource: S17\n---\n# Blue\nOld\nKeep\n'
NEW = BASE.replace(b'Old', b'New (S18)')


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, *args])


@pytest.fixture
def topic(tmp_path):
    path = tmp_path / 'memory/services/blue.md'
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
    assert git(tmp_path, 'show', ':memory/services/blue.md') == staged


def test_night(tmp_path, topic):
    expected = sha256(BASE).hexdigest()
    with pytest.raises(ValueError, match='append'):
        write_topic(tmp_path, topic, expected, NEW, night=True)
    with pytest.raises(ValueError, match='keywords'):
        write_topic(tmp_path, topic, expected, BASE.replace(b'[Blue]', b'[123]'), night=False)
    with pytest.raises(ValueError, match='duplicate YAML key'):
        write_topic(tmp_path, topic, expected, BASE.replace(b'source:', b'source: old\nsource:'), night=False)
    with pytest.raises(ValueError):
        write_topic(tmp_path, topic.with_name('new.md'), 'missing', BASE, night=True)
    added = BASE + b'Alias (S18)\n'
    assert write_topic(tmp_path, topic, expected, added, night=True)
    for _ in range(2):
        with pytest.raises(ValueError, match='clean'):
            write_topic(tmp_path, topic, sha256(added).hexdigest(), added + b'More\n', night=True)
        git(tmp_path, 'add', topic)
    assert topic.read_bytes() == added
