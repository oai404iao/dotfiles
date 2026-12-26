"""Keep only source locations for privacy holds and conflicting evidence."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

AREA = Path(__file__).resolve().parents[1] / '.local/sleep-issues'


def excluded_sources(memory):
    excluded = set()
    for path in (AREA / 'resolved').glob('*.json'):
        data = json.loads(path.read_text())
        for source in data['sources']:
            excluded.add((source['session'], source['pos']))
    for location in memory.withdrawn_sources:
        session, _, pos = location.rpartition(':')
        if pos.isdigit():
            excluded.add((session, int(pos)))
    return excluded


def record(kind, source):
    AREA.mkdir(mode=0o700, parents=True, exist_ok=True)
    if AREA.resolve() != AREA or AREA.stat().st_mode & 0o077:
        raise PermissionError('expected private issue directory')
    key = sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    path = AREA / f'{kind}-{key}.json'
    with tempfile.NamedTemporaryFile('w', dir=AREA) as tmp:
        sources = source if isinstance(source, list) else [source]
        json.dump(dict(kind=kind, sources=sources, created=datetime.now(timezone.utc).isoformat()), tmp)
        tmp.flush()
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            if json.loads(path.read_text())['sources'] != sources:
                raise ValueError('inconsistent issue record')
