#!/usr/bin/env -S uv run --no-project --script
# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
from pathlib import Path
import re
import sys
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "scripts"))
from check_hc_bot import UniqueLoader
from memory_write import digest, locked, replace
from memory_status import ACTIVE_STATUSES, CLOSED_STATUSES, LEGACY_TASKS, TASKS, task_directory

SAFE_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


def identifier(value):
    if not SAFE_ID.fullmatch(value):
        raise ValueError(f"invalid task ID: {value!r}")
    return value


def nonempty(value):
    if not value.strip():
        raise ValueError("value must not be empty")
    return value


def read_all(directory):
    records = {}
    if not directory.exists():
        return records
    for path in sorted(directory.glob("*.md")):
        try:
            text = path.read_bytes().decode("utf-8")
            parts = text.split("\n", 1)
            if len(parts) != 2 or parts[0].rstrip("\r") != "---":
                raise ValueError("missing YAML frontmatter")
            match = re.search(r"(?m)^---[ \t]*\r?$", parts[1])
            if not match:
                raise ValueError("missing frontmatter closing delimiter")
            meta = yaml.load(parts[1][:match.start()], Loader=UniqueLoader)
            body = parts[1][match.end():].removeprefix('\n')
            if not isinstance(meta, dict):
                raise ValueError("frontmatter must be a mapping")
            required = {"id", "type", "router", "workers", "status", "keywords", "verified", "source"}
            if not required <= meta.keys():
                raise ValueError(f"missing fields: {', '.join(sorted(required - meta.keys()))}")
            if not isinstance(meta['id'], str):
                raise ValueError("id must be a string")
            identifier(meta['id'])
            if path.stem != meta['id']:
                raise ValueError("filename and id mismatch")
            if meta['id'] in records:
                raise ValueError("duplicate task id")
            if meta['type'] != 'active' or not isinstance(meta['status'], str) or not meta['status'].strip():
                raise ValueError("invalid type or status")
            if meta['router'] is not None and not isinstance(meta['router'], str):
                raise ValueError("router must be a string or null")
            for field in ('workers', 'keywords'):
                if not isinstance(meta[field], list) or not all(isinstance(v, str) for v in meta[field]):
                    raise ValueError(f"{field} must be a list of strings")
            records[meta['id']] = (path, meta, body, text)
        except (OSError, UnicodeError, yaml.YAMLError, ValueError, TypeError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    return records


def render(meta, body):
    return '---\n' + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + '---\n' + body


def title_line(title):
    nonempty(title)
    if '\n' in title or '\r' in title:
        raise ValueError('title must be a single line')
    return '# ' + title


def edit_body(body, title, content):
    heading = re.search(r'(?m)^# [^\r\n]*', body)
    if content is not None:
        if title is None and not heading:
            raise ValueError('body has no H1 heading; provide --title')
        line = title_line(title) if title is not None else heading.group()
        return (body[:heading.start()] if heading else '') + line + '\n' + content
    if title is not None:
        line = title_line(title)
        return body[:heading.start()] + line + body[heading.end():] if heading else line + '\n' + body
    return body


def create(args, directory):
    if args.command == 'block':
        key = repr((args.object, args.source))
        task_id = 'task-' + uuid.uuid5(uuid.NAMESPACE_URL, key).hex
        meta = dict(id=task_id, type='active', router=args.router, workers=[], status='blocked',
                    keywords=[args.object], verified=None, source=args.source)
        body = title_line('撤回待处理：' + args.object) + f'\n失效范围：{args.scope}\n待处理原文位置：{args.target}\n'
    else:
        task_id = 'task-' + uuid.uuid4().hex
        meta = dict(id=task_id, type='active', router=args.router, workers=args.workers or [],
                    status=args.status, keywords=args.keywords or [], verified=args.verified, source=args.source)
        for field in ('depends_on', 'artifacts'):
            if values := getattr(args, field):
                meta[field] = values
        body = edit_body('', args.title, args.body_file.read_text(encoding='utf-8') if args.body_file else '')
    path = directory / (task_id + '.md')
    with locked(path, directory / '.locks') as current:
        if current is not None:
            if args.command != 'block':
                raise ValueError('task already exists')
            _, existing, old_body, _ = read_all(directory)[task_id]
            if existing['status'] != 'blocked' or existing['source'] != args.source or old_body != body:
                raise ValueError(f'conflicting withdrawal: review {task_id}')
        else:
            replace(path, current, render(meta, body).encode())
    print(task_id)


def fields(parser, update=False):
    parser.add_argument('--title', required=not update)
    parser.add_argument('--router')
    parser.add_argument('--worker', dest='workers', action='append')
    parser.add_argument('--keyword', dest='keywords', action='append')
    parser.add_argument('--depends-on', action='append', type=identifier)
    parser.add_argument('--artifact', dest='artifacts', action='append', type=nonempty)
    parser.add_argument('--status', choices=ACTIVE_STATUSES, default=None if update else 'pending')
    parser.add_argument('--source')
    parser.add_argument('--verified')
    parser.add_argument('--body-file', type=Path)
    if update:
        parser.add_argument('--clear-workers', action='store_true')
        parser.add_argument('--clear-keywords', action='store_true')
        parser.add_argument('--clear-depends-on', action='store_true')
        parser.add_argument('--clear-artifacts', action='store_true')


def main():
    parser = argparse.ArgumentParser(description='Manage active task Markdown records')
    parser.add_argument('--directory', type=Path)
    sub = parser.add_subparsers(dest='command', required=True)
    fields(sub.add_parser('add'))
    block = sub.add_parser('block', help='record a withdrawal without an assigned worker')
    for field in ('object', 'scope', 'source', 'target', 'router'):
        block.add_argument('--' + field, required=True, type=nonempty)
    update = sub.add_parser('update'); update.add_argument('id'); fields(update, True)
    status = sub.add_parser('status'); status.add_argument('id'); status.add_argument('state', choices=ACTIVE_STATUSES)
    search = sub.add_parser('search')
    search.add_argument("--all", action="store_true", help="include done and cancelled tasks")
    search.add_argument('--id'); search.add_argument('--router', action='append'); search.add_argument('--worker', action='append'); search.add_argument('--status', action='append'); search.add_argument('keywords', nargs='*')
    sub.add_parser('show').add_argument('id')
    delete = sub.add_parser('delete')
    delete.add_argument('id')
    for cmd in (update, status, delete):
        cmd.add_argument('--expect', help='SHA256 of task at review time')
    args = parser.parse_args()
    try:
        if getattr(args, 'id', None) is not None:
            identifier(args.id)
        if args.directory is None or args.directory.absolute() in (ROOT / TASKS, ROOT / LEGACY_TASKS):
            args.directory = task_directory(ROOT)
        args.directory = args.directory.resolve()
        if args.command in ('add', 'block'):
            args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        records = read_all(args.directory)
        if args.command == 'search':
            found = []
            for _, m, body, text in records.values():
                if not (args.all or args.id or args.status) and m["status"] in CLOSED_STATUSES:
                    continue
                if args.id and m['id'] != args.id: continue
                if args.router and m['router'] not in args.router: continue
                if args.worker and not any(w in m['workers'] for w in args.worker): continue
                if args.status and m['status'] not in args.status: continue
                items = {k.casefold() for k in m['keywords']}
                folded_body = body.casefold()
                if args.keywords and not any(k.casefold() in items or k.casefold() in folded_body for k in args.keywords): continue
                found.append(text)
            if not found: return 1
            for text in found:
                sys.stdout.write(text)
                if not text.endswith('\n'): print()
            return 0
        if args.command in ('add', 'block'):
            create(args, args.directory)
            return 0
        if args.id not in records:
            raise ValueError(f"task not found: {args.id}")
        path, meta, body, text = records[args.id]
        if args.command == 'show':
            sys.stdout.write(text); return 0
        expected = digest(text.encode())
        if args.expect is not None and args.expect != expected:
            raise ValueError('snapshot changed; reread before writing')
        if args.command == 'delete':
            with locked(path, args.directory / '.locks', expected):
                path.unlink()
            print(args.id); return 0
        if args.command == 'status':
            meta['status'] = args.state
        else:
            for field in ('router', 'status', 'source', 'verified'):
                value = getattr(args, field)
                if value is not None: meta[field] = value
            for field in ('workers', 'keywords', 'depends_on', 'artifacts'):
                value, clear = getattr(args, field), getattr(args, 'clear_' + field)
                if clear and value: raise ValueError('cannot combine clear and replacement options')
                if clear: meta[field] = []
                elif value is not None: meta[field] = value
            content = args.body_file.read_text(encoding='utf-8') if args.body_file is not None else None
            body = edit_body(body, args.title, content)
        with locked(path, args.directory / '.locks', expected) as current:
            if meta['status'] not in ACTIVE_STATUSES:
                raise ValueError('specify a valid status before updating a legacy task')
            replace(path, current, render(meta, body).encode())
        print(args.id); return 0
    except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr); return 2


if __name__ == '__main__':
    sys.exit(main())
