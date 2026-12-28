"""Join explicit task references to local hc dispatches and native conversation text."""

from collections import defaultdict
from contextlib import closing
import datetime as dt
from functools import cache
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from memory_status import CLOSED_STATUSES
from sleep_issues import excluded_sources
from sleep_sessions import agy_history, common, locations, retro

INDEX = retro.SESSION_INDEX_PATH.with_name('dispatch-index.jsonl')
MARKER = re.compile(r'^Task: ([\w-]+) ([0-9a-f]{32})\r?$', re.M)


def session_index():
    sessions, latest = {}, {}
    with retro.SESSION_INDEX_PATH.open() as index:
        for line in index:
            rec = json.loads(line)
            key = rec.get('harness', 'pi') + ':' + rec['session_id']
            sessions[key] = rec
            latest[rec['terminal']] = key
    return sessions, latest


def pi_messages(path, sid):
    with path.open() as stream:
        header = json.loads(next(stream, '{}'))
        if header.get('type') != 'session' or header.get('id') != sid:
            raise ValueError('Pi session mismatch')
        for pos, line in enumerate(stream, 2):
            obj = json.loads(line)
            if obj.get('type') != 'message':
                continue
            msg = obj['message']
            if msg['role'] not in ('user', 'assistant'):
                continue
            content = msg['content']
            if isinstance(content, list):
                text = [part['text'] for part in content if part['type'] == 'text']
                content = text[0] if len(text) == 1 else text
            if content or msg['role'] == 'user':
                yield obj['id'], pos, msg['role'], obj.get('timestamp'), content


def agy_messages(path, sid):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('SELECT cascade_id FROM trajectory_meta LIMIT 1').fetchone() != (sid,):
            raise ValueError('agy session mismatch')
        for row in db.execute('SELECT idx,step_type,status,metadata,step_payload,error_details '
                              'FROM steps WHERE step_type IN (14,15) ORDER BY idx'):
            event, _ = agy_history.decode_agy_step_detail(*row, dt.timezone.utc)
            if row[2] == 3 and (event['content'] or event['role'] == 'user'):
                yield str(row[0]), row[0], event['role'], event['ts'], event['content']


def envelope(text):
    text = text.strip()
    sender = common.HC_FROM.match(text)
    if not sender or not text.endswith('</hc>') or text.count('</hc>') != 1:
        return ''
    return text[sender.end():].removesuffix('</hc>')


def messages(key, path, excluded, *, first_input=False):
    harness, sid = key.split(':', 1)
    parse = pi_messages if harness == 'pi' else agy_messages
    for native, pos, role, timestamp, content in parse(path, sid):
        if (key, pos) in excluded or (sid, pos) in excluded or f'{key}:{native}' in excluded:
            if first_input and role == 'user':
                return
            continue
        text = content if isinstance(content, str) else '\n'.join(content)
        sender = common.HC_FROM.match(text.lstrip()) if role == 'user' else None
        kind = role
        if sender:
            kind = 'report' if common.STATUS.match(text.lstrip(), sender.end()) else 'forward'
        elif role == 'user' and common.AUTOMATED.match(text.lstrip()):
            kind = 'automated'
        yield dict(id=f'{key}:{native}', session=key, pos=pos, role=role, kind=kind,
                   sender=sender[1] if sender else None, timestamp=timestamp), content


class Maps:
    def __init__(self, memory, live):
        if memory.paused:
            raise ValueError('memory paused')
        self.pages = {p.stem: page for p, page in memory.tasks.items()
                      if p.stem not in memory.excluded_tasks and page.meta.get('id') == p.stem}
        self.excluded = excluded_sources(memory) | memory.withdrawn_sources
        self.sessions, self.latest = session_index()
        self.files = locations()
        self.live = {t['address']: t for t in live['terminals']}
        self.terminal = os.environ.get('HC_TERMINAL_ID')
        pi = os.environ.get('PI_SESSION_ID')
        self.key = 'pi:' + pi if pi else self.latest.get(self.terminal)
        caller = self.check_session(self.key, self.terminal)
        if self.key.startswith('pi:') and (not pi or os.environ.get('PI_SESSION_FILE')
                and Path(os.environ['PI_SESSION_FILE']) != self.files[self.key]):
            raise ValueError('current Pi session mismatch')
        self.router = not caller.get('parent') and caller.get('role') in ('', None, 'router')
        self.rows = defaultdict(list)
        self.last = {}
        if INDEX.exists():
            for line in INDEX.read_text().splitlines():
                row = json.loads(line)
                if 'terminal' in row:
                    self.last[row['terminal']] = row
                if row.get('task') in self.pages:
                    self.rows[row['task']].append(row)

    def check_session(self, key, terminal):
        rec = self.sessions.get(key, {})
        if key not in self.files or rec.get('terminal') != terminal:
            raise ValueError('current session not registered')
        term = self.live.get(terminal)
        if (not term or term['state'] != 'live' or (term.get('parent') or '') != (rec.get('parent') or '')
                or (term.get('template') or '') != (rec.get('role') or '')):
            raise ValueError('expected a registered live hc session')
        return rec

    def events(self, key):
        if key not in self.files:
            raise ValueError('session unavailable')
        return messages(key, self.files[key], self.excluded)

    def owner(self, task):
        return self.router and task in self.pages and self.pages[task].meta.get('router') == self.terminal

    def link(self, task, ids, worker):
        if not self.owner(task):
            raise ValueError('only the owning Router can link sources')
        wanted = set(ids)
        refs = {m['id']: m['pos'] for m, _ in self.events(self.key)
                if m['id'] in wanted or m['id'].rsplit(':', 1)[1] in wanted}
        if len(refs) != len(wanted):
            raise ValueError('unknown, duplicate or excluded message')
        row = dict(task=task, source_session=self.key, refs=refs, ts=dt.datetime.now(dt.UTC).isoformat())
        if worker:
            key = self.latest.get(worker)
            rec = self.check_session(key, worker)
            if (self.last.get(worker, {}).get('task') or rec.get('parent') != self.terminal
                    or worker not in self.pages[task].meta.get('workers', [])):
                raise ValueError('expected a registered direct worker of this task')
            row['participant'] = key
        with INDEX.open('a') as index:
            index.write(json.dumps(row) + '\n')
        return row

    @cache
    def first_dispatch(self, key):
        for meta, content in messages(key, self.files[key], self.excluded, first_input=True):
            if meta['role'] == 'user':
                if isinstance(content, str) and (marker := MARKER.search(envelope(content))):
                    return meta, marker.groups()
                break
        return None, None

    def handoff(self, key, row):
        rec = self.sessions[key]
        if (row.get('first_message') not in ('sent', 'recovered') or row.get('terminal') != rec['terminal']
                or row.get('role') != rec.get('role') or row.get('parent') != rec.get('parent')
                or key not in self.files):
            return None
        first, marker = self.first_dispatch(key)
        if first and first['sender'] == row['parent'] and marker == (row['task'], row['dispatch']):
            return first

    def allowed(self, task):
        return task in self.pages and (self.owner(task) or any(
            row.get('participant') == self.key or self.handoff(self.key, row) for row in self.rows[task]))

    def scope(self, task):
        if not self.allowed(task):
            raise ValueError('task unavailable to this session')
        return dict(task=task, parent_session=self.key, dispatch=uuid.uuid4().hex)

    def tasks(self, include_closed):
        tasks = []
        for task, page in sorted(self.pages.items()):
            if not self.router and not self.allowed(task):
                continue
            meta = page.meta
            if not include_closed and meta['status'] in CLOSED_STATUSES:
                continue
            workers = meta.get('workers') or []
            agents = []
            dispatches = {r['terminal']: r for r in self.rows[task] if 'terminal' in r}
            for terminal in dict.fromkeys([*workers, *dispatches]):
                row = dispatches.get(terminal, {})
                last = self.last.get(terminal, {})
                current = self.live.get(terminal, {})
                if (row and last != row) or (last.get('task') and last.get('task') != task):
                    current = {}
                agents.append(dict(terminal=terminal, assigned=terminal in workers,
                                   role=row.get('role', current.get('template')),
                                   parent=row.get('parent', current.get('parent')),
                                   cwd=current.get('cwd'), state=current.get('state'), status=current.get('status'),
                                   first_message=row.get('first_message')))
            tasks.append(dict(id=task, title=page.title, status=meta['status'], router=meta['router'],
                              agents=agents, depends_on=meta.get('depends_on', []), artifacts=meta.get('artifacts', [])))
        return dict(tasks=tasks)

    def context(self, task, search, read):
        if not self.allowed(task):
            raise ValueError('task unavailable to this session')
        refs = defaultdict(dict)
        participants = {}
        for row in self.rows[task]:
            if 'source_session' in row:
                refs[row['source_session']].update(row['refs'])
                if 'participant' in row:
                    participants[row['participant']] = row['source_session']
            elif row['first_message'] in ('sent', 'recovered'):
                for key, rec in self.sessions.items():
                    if rec['terminal'] == row['terminal'] and (first := self.handoff(key, row)):
                        participants[key] = row['parent_session']
                        refs[key][first['id']] = first['pos']
        keys = dict.fromkeys([*participants.values(), *refs, *participants])
        terminals = {self.sessions[key]['terminal'] for key in keys}
        sessions, found, output = [], {}, []
        for key in keys:
            rec = self.sessions[key]
            sessions.append(dict(id=key, terminal=rec['terminal'], role=rec.get('role') or 'router',
                                 parent=participants.get(key)))
            for meta, content in self.events(key):
                text = content if isinstance(content, str) else '\n'.join(content)
                if refs[key].get(meta['id']) != meta['pos']:
                    if meta['sender'] not in terminals:
                        continue
                    body = envelope(text)
                    if status := common.STATUS.match(body):
                        body = body[status.end():].lstrip()
                    if not body.startswith(f'[{task}]'):
                        continue
                if search and search.casefold() not in text.casefold():
                    continue
                if read and meta['id'] in read:
                    found[meta['id']] = dict(meta, content=content)
                output.append(meta)
        if read:
            if not set(read) <= found.keys():
                raise ValueError('message unavailable to this task')
            return dict(task=task, messages=[found[i] for i in read])
        return dict(task=task, sessions=sessions, messages=output)
