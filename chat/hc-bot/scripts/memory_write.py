# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from check_hc_bot import _expected_topic_types, check_topic


def snapshot(path):
    if path.is_symlink():
        raise ValueError('symlink target')
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def digest(data):
    return 'missing' if data is None else sha256(data).hexdigest()


@contextmanager
def locked(path, locks, expected=None):
    locks.mkdir(parents=True, exist_ok=True)
    key = sha256(os.fsencode(path.absolute())).hexdigest()
    with (locks / key).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = snapshot(path)
        if expected is not None and digest(current) != expected:
            raise ValueError('snapshot changed; reread before writing')
        yield current


def replace(path, current, candidate):
    if candidate == current:
        return False
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(f.name)
    try:
        with f:
            f.write(candidate)
        if current is not None:
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if snapshot(path) != current:
            raise ValueError('snapshot changed during write')
        os.replace(temp, path)
        return True
    finally:
        temp.unlink(missing_ok=True)


def write_topic(root, path, expected, candidate, *, night):
    if path.resolve() != path or path.suffix != '.md':
        raise ValueError('expected a canonical Markdown path')
    entry = path == root / 'memory.md'
    if not entry and not _expected_topic_types(root / 'memory', path):
        raise ValueError('not a memory topic')
    if night and (entry or expected == 'missing'):
        raise ValueError('night requires an existing topic')
    with locked(path, root / '.local/memory-locks', expected) as current:
        text = candidate.decode('utf-8')
        if not text.strip():
            raise ValueError('empty candidate')
        if not entry:
            errors = check_topic(root, path, text)
            if errors:
                raise ValueError('; '.join(errors))
        if current == candidate:
            return False
        if night:
            if check_topic(root, path, current.decode('utf-8')):
                raise ValueError('night requires a valid existing topic')
            prefix = current if current.endswith(b'\n') else current + b'\n'
            if not candidate.startswith(prefix) or not candidate[len(prefix):].strip():
                raise ValueError('night can only append lines')
            rel = path.relative_to(root).as_posix()
            git = ['git', '-C', root, '--literal-pathspecs', '--no-optional-locks']
            head = subprocess.check_output([*git, 'show', f'HEAD:{rel}'])
            status = subprocess.check_output([*git, 'status', '--porcelain', '--', rel])
            if status or head != current:
                raise ValueError('night requires a clean tracked target')
        path.parent.mkdir(parents=True, exist_ok=True)
        return replace(path, current, candidate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Apply reviewed Markdown from stdin')
    parser.add_argument('path', type=Path)
    parser.add_argument('--expect', required=True, help='original SHA256 or missing')
    parser.add_argument('--mode', choices=('manual', 'night'), required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        changed = write_topic(root, root / args.path, args.expect, sys.stdin.buffer.read(), night=args.mode == 'night')
        print('updated' if changed else 'unchanged')
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
