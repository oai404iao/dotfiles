# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
from datetime import date
from pathlib import Path
import re

import yaml

from memory_status import CLOSED_STATUSES, LEGACY_TASKS, TASKS, task_directory

ROOT = Path(__file__).resolve().parents[1]
FRONT = re.compile(r'\A---\n(.*?)^---[ \t]*(?:\n|$)', re.M | re.S)
HEADING = re.compile(r'^#{1,6}\s+(.+)')
REASONS = ('标题', '正文', '文件名', '精确别名', '任务字段', '出处', '子串')


def files(args):
    if args.journal:
        folder = ROOT / '.local/journal'
        if folder.resolve() != folder:
            raise ValueError('expected local journal')
        for path in folder.glob('????-??-??.md'):
            day = date.fromisoformat(path.stem)
            if args.since <= day < args.until:
                yield path
        return
    if args.project:
        yield from (ROOT / 'memory/projects' / args.project).glob('*.md')
        return
    for path in (ROOT / 'memory').rglob('*.md'):
        if not path.is_relative_to(ROOT / LEGACY_TASKS):
            yield path
    yield from task_directory(ROOT).glob('*.md')
    if args.all:
        for name in ('memory.md', 'AGENTS.md', 'dispatch-brief.md'):
            yield ROOT / name
        for name in ('MEMORY.md', 'SOUL.md'):
            yield from (ROOT / 'bots').glob(f'*/{name}')


def read(text):
    front = FRONT.match(text)
    if not front:
        return {}, text
    try:
        data = yaml.safe_load(front[1])
    except yaml.YAMLError:
        return {}, text
    return data if isinstance(data, dict) else {}, text[front.end():]


def sections(lines, offset):
    start, title = 0, ''
    fence = None
    for i, line in enumerate(lines):
        if fence:
            if line.startswith(fence):
                fence = None
        elif line.startswith(('```', '~~~')):
            fence = line[:3]
        elif heading := HEADING.match(line):
            if i > start:
                yield offset + start, title, lines[start:i]
            start, title = i, heading[1]
    yield offset + start, title, lines[start:]


def hits(path, patterns, args):
    rel = path.relative_to(ROOT)
    text = path.read_text(encoding='utf-8')
    meta, body = read(text)
    task = rel.parent in (TASKS, LEGACY_TASKS)
    if task and not args.all and meta.get('status') in CLOSED_STATUSES:
        return
    names = {path.stem.casefold(), path.name.casefold()}
    if path.stem == 'index':
        names.add(path.parent.name.casefold())
    aliases = meta.get('keywords')
    aliases = {str(k).casefold() for k in aliases} if isinstance(aliases, list) else set()
    header = text[:len(text) - len(body)]
    parts = list(sections(body.splitlines(), header.count('\n') + 1))
    title = next((name for _, name, _ in parts if name), '')
    info = f"页级核实 {meta['verified']}" if meta.get('verified') else '待核实'
    if args.journal:
        info = '历史，非现状或授权'
    elif task:
        info = f"{meta.get('status')} Router {meta.get('router')}"
    for word, pattern in patterns.items():
        found = False
        page_title = None
        for start, section, lines in parts:
            if len(parts) > 1 and lines[0].startswith('# ') and not any(map(str.strip, lines[1:])):
                if pattern.search(section):
                    page_title = start
                continue
            matches = [(0 if HEADING.match(line) and i == 0 else 1, start + i)
                       for i, line in enumerate(lines) if pattern.search(line)]
            if not matches:
                matches = [(6, start + i) for i, line in enumerate(lines) if word in line.casefold()]
            if not matches:
                continue
            rank, number = min(matches)
            found |= rank < 6
            detail = '\n'.join(lines).strip() if args.show and not task else ''
            if detail and meta.get('source'):
                detail += f"\n页级出处：{meta['source']}"
            yield word, (task, rank, rel, start, number, section, info, detail)
        if found:
            continue
        if page_title:
            rank = 0
        elif args.journal:
            continue
        elif word in names:
            rank = 2
        elif word in aliases:
            rank = 3
        elif task and pattern.search(header):
            rank = 4
        elif args.all and not task and word in str(meta.get('source', '')).casefold():
            number = next((i for i, line in enumerate(header.splitlines(), 1) if line.startswith('source:')), 1)
            yield word, (task, 5, rel, 0, number, title, info + '；仅定位', '')
            continue
        elif any(word in name for name in names | aliases):
            rank = 6
        else:
            continue
        yield word, (task, rank, rel, 0, page_title or 1, title, info + '；仅定位', '')


def main():
    parser = argparse.ArgumentParser(description='按任一关键词检索 Markdown 小节', allow_abbrev=False)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--journal', action='store_true', help='仅查本机历史，日期含起点不含终点')
    scope.add_argument('--project', help='仅查指定项目目录名')
    parser.add_argument('--since', type=date.fromisoformat)
    parser.add_argument('--until', type=date.fromisoformat)
    parser.add_argument('--show', action='store_true', help='展开命中小节和页级出处，不展开任务')
    parser.add_argument('--all', action='store_true', help='含出处、根入口、角色文件、已结束任务及子串')
    parser.add_argument('words', nargs='*')
    args, literals = parser.parse_known_args()
    args.words.extend(literals)
    if not args.words or not all(args.words):
        parser.error('至少需要一个关键词')
    if args.project is not None and (not args.project or Path(args.project).name != args.project or args.project == '..'):
        parser.error('需要项目目录名')
    if (args.since or args.until) and not args.journal:
        parser.error('日期只用于 --journal')
    args.since = args.since or date.min
    args.until = args.until or date.max
    if args.since >= args.until:
        parser.error('截止日期必须晚于起点')
    patterns = {}
    for word in args.words:
        literal = re.escape(word)
        if re.fullmatch(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', word):
            literal = rf'(?<![A-Za-z0-9]){literal}(?![A-Za-z0-9])'
        patterns[word.casefold()] = re.compile(literal, re.I)
    matches = [(word, hit) for path in files(args) if path.is_file() and path.resolve() == path
               for word, hit in hits(path, patterns, args)]
    direct = {word for word, hit in matches if hit[1] < 6}
    seen = set()
    group = None
    for word, (task, rank, path, start, number, section, info, detail) in sorted(matches, key=lambda item: item[1]):
        key = (path, 0 if task else start)
        if key in seen or (rank == 6 and word in direct and not args.all):
            continue
        if group != task:
            print('== 本机历史 ==' if args.journal else '== 短期任务 ==' if task else '== 长期记忆与入口 ==')
            group = task
        seen.add(key)
        print(f'[{REASONS[rank]}: {word}] {path}:{number}  {section}  [{info}]')
        if detail:
            print(detail)
    if not seen:
        print('未命中:', *args.words)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
