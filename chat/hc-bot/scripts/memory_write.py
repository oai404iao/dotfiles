# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
import fcntl
from contextlib import contextmanager
from datetime import date
from difflib import SequenceMatcher
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from check_hc_bot import _expected_topic_types, check_topic
from memory_markdown import Memory, PAUSED


def snapshot(path, *, private=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('expected a regular file')
        if private and (info.st_uid != os.getuid() or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError('expected an owned, private 0600 file')
        return f.read()


def digest(data):
    return 'missing' if data is None else sha256(data).hexdigest()


@contextmanager
def locked(path, locks, expected=None, *, private=False):
    locks.mkdir(parents=True, exist_ok=True)
    key = sha256(os.fsencode(path.absolute())).hexdigest()
    with (locks / key).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = snapshot(path, private=private)
        if expected is not None and digest(current) != expected:
            raise ValueError('snapshot changed; reread before writing')
        yield current


def replace(path, current, candidate, *, private=False):
    if candidate == current:
        return False
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(f.name)
    try:
        with f:
            f.write(candidate)
        if private:
            temp.chmod(0o600)
        elif current is not None:
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if snapshot(path, private=private) != current:
            raise ValueError('snapshot changed during write')
        if current is None:
            os.link(temp, path)
            temp.unlink()
        else:
            os.replace(temp, path)
        if snapshot(path, private=private) != candidate:
            raise ValueError('snapshot changed after write')
        return True
    finally:
        temp.unlink(missing_ok=True)


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, '--literal-pathspecs', '--no-optional-locks', *args])


def ignored(root, rel):
    result = subprocess.run(['git', '-C', root, 'check-ignore', '-q', '--', rel])
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def night_base(root, path, current):
    rel = path.relative_to(root).as_posix()
    commit = git(root, 'rev-parse', '--verify', 'HEAD').strip().decode()
    tree = git(root, 'ls-tree', '-z', commit, '--', rel)
    index = git(root, 'ls-files', '--stage', '-z', '--', rel)
    if not tree and not index and current is None:
        parts = path.relative_to(root).parts
        if len(parts) != 4 or parts[:2] != ('memory', 'projects') or parts[-1] != 'index.md':
            raise ValueError('night creates only memory/projects/<id>/index.md')
        if ignored(root, rel) or parts[2].startswith('.'):
            raise ValueError('ignored project')
        return commit, None
    if not tree.startswith(b'100644 blob ') or current is None:
        raise ValueError('night requires a tracked regular file; missing or deleted target')
    oid = tree.split(b'\t', 1)[0].split()[2]
    if index != b'100644 ' + oid + b' 0\t' + os.fsencode(rel) + b'\0':
        raise ValueError('staged or unmerged target')
    return commit, git(root, 'cat-file', 'blob', oid)


def changed_ranges(current, other, reverse):
    lines = current.splitlines(keepends=True)
    target = other.splitlines(keepends=True)
    if reverse:
        lines.reverse()
        target.reverse()
    for tag, i, j, a, b in SequenceMatcher(None, lines, target, autojunk=False).get_opcodes():
        if tag == 'delete' and i and lines[i - 1] == lines[j - 1]:
            raise ValueError('ambiguous repeated working line')
        if tag == 'insert' and a and target[a - 1] == target[b - 1]:
            raise ValueError('ambiguous repeated inserted line')
        if tag != 'equal':
            if reverse:
                yield len(lines) - j, len(lines) - i, tuple(reversed(target[a:b]))
            else:
                yield i, j, tuple(target[a:b])


def edits(current, other):
    spans = set(changed_ranges(current, other, False))
    if spans != set(changed_ranges(current, other, True)):
        raise ValueError('ambiguous working change positions')
    return spans


def check_overlap(base, current, candidate):
    if base == current:
        return
    protected = edits(current, base)
    for start, end, added in edits(current, candidate):
        for left, right, removed in protected:
            if (end == left or start == right) and not set(removed).isdisjoint(added):
                raise ValueError('night edit overlaps a working deletion')
            if left == right:
                conflict = start <= left <= end
            elif start == end:
                conflict = left < start < right
            else:
                conflict = max(left, start) < min(right, end)
            if conflict:
                raise ValueError('night edit overlaps working changes')


@contextmanager
def versioned(root, path, mode, expected=None):
    locks = root / '.local/memory-locks'
    if path.resolve() != path or locks.resolve() != locks or path.suffix != '.md':
        raise ValueError('expected canonical paths')
    if mode == 'drafts':
        if path != root / '.local/memory-drafts.md':
            raise ValueError('expected .local/memory-drafts.md')
    elif mode == 'journal':
        if path.parent != root / '.local/journal' or date.fromisoformat(path.stem).isoformat() != path.stem:
            raise ValueError('expected .local/journal/YYYY-MM-DD.md')
        if path.parent.exists() and stat.S_IMODE(path.parent.stat().st_mode) != 0o700:
            raise ValueError('expected private journal directory (0700)')
    elif path == root / 'memory.md':
        if mode != 'manual':
            raise ValueError('night cannot edit memory.md')
    elif not _expected_topic_types(root / 'memory', path):
        raise ValueError('not a memory topic')
    private = mode in ('drafts', 'journal')
    with locked(path, locks, private=private) as current:
        version = digest(current)
        base = None
        if private:
            rel = path.relative_to(root)
            if git(root, 'ls-files', '--', rel) or not ignored(root, rel):
                raise ValueError('private file must be ignored and untracked')
        elif mode == 'night':
            memory = Memory(root)
            if memory.paused:
                raise ValueError(PAUSED)
            commit, base = night_base(root, path, current)
            holds = json.dumps(memory.withdrawals, sort_keys=True)
            version = digest(os.fsencode(path) + b'\0' + f'{commit}:{version}:{holds}'.encode())
        if expected is not None and version != expected:
            raise ValueError('snapshot changed; reread before writing')
        yield version, current, base


def read_version(root, path, mode):
    with versioned(root, path, mode) as (version, current, _):
        return version, current


def write_drafts(root, path, expected, candidate):
    candidate.decode('utf-8')
    with versioned(root, path, 'drafts', expected) as (_, current, _):
        return replace(path, current, candidate, private=True)


def write_journal(root, path, expected, candidate):
    with versioned(root, path, 'journal', expected) as (_, current, _):
        header = f'# {path.stem}（新加坡时间）\n'.encode()
        if not candidate.startswith(current or header):
            raise ValueError('keep the dated header and existing journal entries')
        entry = candidate[len(current or header):].decode().strip()
        if not entry.startswith('## ') or not entry.partition('\n')[2].strip() or '\n出处：' in entry:
            raise ValueError('append a heading and decision; keep sources in private reports')
        path.parent.mkdir(mode=0o700, exist_ok=True)
        return replace(path, current, candidate, private=True)


def write_topic(root, path, expected, candidate, *, night):
    mode = 'night' if night else 'manual'
    with versioned(root, path, mode, expected) as (_, current, base):
        text = candidate.decode('utf-8')
        if not text.strip():
            raise ValueError('empty candidate')
        if path != root / 'memory.md':
            errors = check_topic(root, path, text)
            if errors:
                raise ValueError('; '.join(errors))
        if current == candidate:
            return False
        if night and current is not None:
            if check_topic(root, path, current.decode('utf-8')):
                raise ValueError('night requires a valid existing topic')
            check_overlap(base, current, candidate)
        path.parent.mkdir(parents=True, exist_ok=True)
        return replace(path, current, candidate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Read a version or apply reviewed Markdown from stdin')
    parser.add_argument('path', type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--expect', help='version returned by --read')
    action.add_argument('--read', action='store_true')
    parser.add_argument('--mode', choices=('manual', 'night', 'drafts', 'journal'), required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    path = root / args.path
    try:
        if args.read:
            version, content = read_version(root, path, args.mode)
            print(json.dumps({'version': version, 'content': None if content is None else content.decode()}, ensure_ascii=False))
        else:
            candidate = sys.stdin.buffer.read()
            if args.mode == 'drafts':
                changed = write_drafts(root, path, args.expect, candidate)
            elif args.mode == 'journal':
                changed = write_journal(root, path, args.expect, candidate)
            else:
                changed = write_topic(root, path, args.expect, candidate, night=args.mode == 'night')
            print('updated' if changed else 'unchanged')
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
