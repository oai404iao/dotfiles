#!/usr/bin/env -S uv run --no-project --script
# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

import yaml

DEFAULT_DIR = Path(__file__).resolve().parents[4] / "memory" / "active-tasks"
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


class UniqueLoader(yaml.SafeLoader):
    pass


def mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise ValueError(f"duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)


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
            text = path.read_text(encoding="utf-8")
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


def atomic_write(path, text):
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
            name = f.name
            f.write(text)
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def fields(parser, update=False):
    parser.add_argument('--title', required=not update)
    parser.add_argument('--router')
    parser.add_argument('--worker', action='append')
    parser.add_argument('--keyword', action='append')
    parser.add_argument('--status', default=None if update else 'pending')
    parser.add_argument('--source')
    parser.add_argument('--verified')
    parser.add_argument('--body-file', type=Path)
    if update:
        parser.add_argument('--clear-workers', action='store_true')
        parser.add_argument('--clear-keywords', action='store_true')


def main():
    parser = argparse.ArgumentParser(description='Manage active task Markdown records')
    parser.add_argument('--directory', type=Path, default=DEFAULT_DIR)
    sub = parser.add_subparsers(dest='command', required=True)
    fields(sub.add_parser('add'))
    update = sub.add_parser('update'); update.add_argument('id'); fields(update, True)
    status = sub.add_parser('status'); status.add_argument('id'); status.add_argument('state')
    search = sub.add_parser('search')
    search.add_argument('--id'); search.add_argument('--router', action='append'); search.add_argument('--worker', action='append'); search.add_argument('--status', action='append'); search.add_argument('keywords', nargs='*')
    for cmd in ('show', 'delete'):
        sub.add_parser(cmd).add_argument('id')
    args = parser.parse_args()
    try:
        if getattr(args, 'id', None) is not None:
            identifier(args.id)
        records = read_all(args.directory)
        if args.command == 'search':
            found = []
            for _, m, body, text in records.values():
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
        if args.command == 'add':
            meta = dict(id='task-' + uuid.uuid4().hex, type='active', router=args.router, workers=args.worker or [], status=nonempty(args.status), keywords=args.keyword or [], verified=args.verified, source=args.source)
            body = edit_body('', args.title, args.body_file.read_text(encoding='utf-8') if args.body_file else '')
            args.directory.mkdir(parents=True, exist_ok=True)
            while True:
                path = args.directory / (meta['id'] + '.md')
                try:
                    with path.open('x', encoding='utf-8') as f: f.write(render(meta, body))
                    break
                except FileExistsError:
                    meta['id'] = 'task-' + uuid.uuid4().hex
            print(meta['id']); return 0
        if args.id not in records:
            raise ValueError(f"task not found: {args.id}")
        path, meta, body, text = records[args.id]
        if args.command == 'show':
            sys.stdout.write(text); return 0
        if args.command == 'delete':
            path.unlink(); print(args.id); return 0
        if args.command == 'status':
            meta['status'] = nonempty(args.state)
        else:
            if args.clear_workers and args.worker or args.clear_keywords and args.keyword:
                raise ValueError('cannot combine clear and replacement options')
            for field in ('router', 'status', 'source', 'verified'):
                value = getattr(args, field)
                if value is not None: meta[field] = nonempty(value) if field == 'status' else value
            for field, value, clear in (('workers', args.worker, args.clear_workers), ('keywords', args.keyword, args.clear_keywords)):
                if clear: meta[field] = []
                elif value is not None: meta[field] = value
            content = args.body_file.read_text(encoding='utf-8') if args.body_file is not None else None
            body = edit_body(body, args.title, content)
        atomic_write(path, render(meta, body)); print(args.id); return 0
    except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr); return 2


if __name__ == '__main__':
    sys.exit(main())
