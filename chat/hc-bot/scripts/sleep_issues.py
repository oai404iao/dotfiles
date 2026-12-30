"""Read confirmed exclusions for Sleep and task context."""

import json
from pathlib import Path

AREA = Path(__file__).resolve().parents[1] / '.local/sleep-issues'


def excluded_sources(memory):
    excluded = set()
    resolved = AREA / 'resolved'
    if resolved.resolve() != resolved:
        raise ValueError('expected local source exclusions')
    for path in resolved.glob('*.json'):
        data = json.loads(path.read_text())
        for source in data['sources']:
            excluded.add((source['session'], source['pos']))
    for location in memory.withdrawn_sources:
        session, _, pos = location.rpartition(':')
        if pos.isdigit():
            excluded.add((session, int(pos)))
    return excluded
