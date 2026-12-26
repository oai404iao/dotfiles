# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import sys

from memory_markdown import Memory, PAUSED, ROOT
from memory_status import CLOSED_STATUSES, LEGACY_TASKS

REASONS = ('标题', '正文', '文件名', '精确别名', '任务字段', '子串')


def files(args, memory):
    if args.journal:
        folder = ROOT / '.local/journal'
        if folder.resolve() != folder:
            raise ValueError('expected local journal')
        for path in folder.glob('????-??-??.md'):
            if args.since <= date.fromisoformat(path.stem) < args.until:
                yield path.relative_to(ROOT)
        return
    if args.project:
        for path in (ROOT / 'memory/projects' / args.project).glob('*.md'):
            yield path.relative_to(ROOT)
        return
    for path in (ROOT / 'memory').rglob('*.md'):
        rel = path.relative_to(ROOT)
        if not rel.is_relative_to(LEGACY_TASKS):
            yield rel
    if args.worker:
        return
    yield Path('memory.md')
    if not args.read and not args.list:
        yield from memory.tasks
    if args.all:
        yield Path('AGENTS.md')
        yield Path('dispatch-brief.md')
        for name in ('MEMORY.md', 'SOUL.md'):
            for path in (ROOT / 'bots').glob(f'*/{name}'):
                yield path.relative_to(ROOT)


def hits(page, patterns, args):
    path = page.path
    names = {path.stem.casefold(), path.name.casefold()}
    if path.stem == 'index':
        names.add(path.parent.name.casefold())
    aliases = {name.casefold() for name in page.aliases}
    for word, pattern in patterns.items():
        found = False
        for section in page.sections:
            if pattern.search(section.title):
                rank, line = 0, section.start
            elif path == Path('memory.md') and not args.all:
                continue
            elif line := next((n for n, text in section.numbered() if pattern.search(text)), None):
                rank = 1
            elif line := next((n for n, text in section.numbered() if word in text.casefold()), None):
                rank = 5
            else:
                continue
            found |= rank < 5
            yield word, rank, section, line
        if found or args.journal:
            continue
        if word in names:
            rank = 2
        elif word in aliases:
            rank = 3
        elif page.task and any(pattern.search(str(page.meta.get(key, ''))) for key in
                               ('id', 'router', 'workers', 'status', 'keywords')):
            rank = 4
        elif any(word in name for name in names | aliases):
            rank = 5
        else:
            continue
        yield word, rank, None, None


def print_section(section, numbers=None):
    for n, text in section.numbered():
        if text and (numbers is None or n in numbers):
            print(f'  {n}: {text}')


def show_hits(pages, patterns, args):
    matches = [(path, word, rank, section, line) for path, page in pages.items()
               for word, rank, section, line in hits(page, patterns, args)]
    direct = {word for _, word, rank, _, _ in matches if rank < 5}
    grouped = defaultdict(list)
    for path, word, rank, section, line in matches:
        if rank == 5 and word in direct and not args.all:
            continue
        start = section.start if section and not pages[path].task else 0
        grouped[path, start].append((rank, word, line, section))

    def order(key):
        path, start = key
        group = grouped[key]
        count = len(group) if start else 1
        return pages[path].task, -count, min(m[0] for m in group), path, start

    previous = None
    for path, start in sorted(grouped, key=order):
        page = pages[path]
        if previous != page.task:
            print('== 本机历史（非现状或授权）==' if args.journal else '== 短期任务 ==' if page.task else '== 长期记忆与入口 ==')
            previous = page.task
        items = grouped[path, start]
        rank, _, _, section = min(items, key=lambda item: item[0])
        words = ', '.join(dict.fromkeys(m[1] for m in items))
        prefix = f'[{REASONS[rank]}: {words}] {path}'
        if page.task:
            print(f"{prefix}  {page.title}  [{page.meta.get('status')} Router {page.meta.get('router')}]")
        elif section is None:
            titles = '、'.join(f'{s.title}:{s.start}' for s in page.sections if s.title)
            print(f'{prefix}  [候选，仅定位] {titles}')
        else:
            print(f'{prefix}:{start}  {section.title}')
            if path == Path('memory.md') and not args.all:
                continue
            print_section(section, None if args.show else {m[2] for m in items})
    return bool(grouped)


def main():
    parser = argparse.ArgumentParser(description='按关键词检索 Markdown 小节，或读取指定页', allow_abbrev=False)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--journal', action='store_true', help='仅查本机历史，日期含起点不含终点')
    scope.add_argument('--project', help='仅查指定项目目录名')
    parser.add_argument('--since', type=date.fromisoformat)
    parser.add_argument('--until', type=date.fromisoformat)
    parser.add_argument('--worker', action='store_true', help='仅查 Worker 可用的主题和偏好')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--read', metavar='路径[#标题]', help='按仓库相对路径读取原文')
    mode.add_argument('--list', action='store_true', help='列出可读页面')
    mode.add_argument('--show', action='store_true', help='展开命中小节，不展开任务')
    parser.add_argument('--all', action='store_true', help='含根入口正文、角色文件、已结束任务及子串')
    parser.add_argument('words', nargs='*')
    args, literals = parser.parse_known_args()
    args.words.extend(literals)
    if args.worker and (args.journal or args.all):
        parser.error('Worker 不查历史或扩展范围')
    if args.read is not None or args.list:
        if args.words or args.read == '':
            parser.error('列页或读取原文时请勿添加关键词，路径不能为空')
    elif not args.words or not all(args.words):
        parser.error('至少需要一个关键词')
    if args.project is not None and (not args.project or Path(args.project).name != args.project or args.project == '..'):
        parser.error('需要项目目录名')
    if (args.since or args.until) and not args.journal:
        parser.error('日期只用于 --journal')
    args.since = args.since or date.min
    args.until = args.until or date.max
    if args.since >= args.until:
        parser.error('截止日期必须晚于起点')
    memory = Memory()
    if memory.paused:
        sys.exit(PAUSED)
    target, _, title = (args.read or '').partition('#')
    pages = {}
    for path in sorted(files(args, memory)):
        if args.read and str(path) != target:
            continue
        page = memory.read(path, worker=args.worker)
        if not page or (page.task and not args.all and page.meta.get('status') in CLOSED_STATUSES):
            continue
        pages[path] = page
    if args.list:
        for page in pages.values():
            print(page.path, page.title)
        return 0
    if args.read:
        for page in pages.values():
            selected = list(page.select(title))
            if selected:
                print(page.path)
                for section in selected:
                    print_section(section)
                return 0
        sys.exit('原文不可用或不在当前范围，请用 --list 查可读入口。')
    patterns = {}
    for word in args.words:
        literal = re.escape(word)
        if re.fullmatch(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', word):
            literal = rf'(?<![A-Za-z0-9]){literal}(?![A-Za-z0-9])'
        patterns[word.casefold()] = re.compile(literal, re.I)
    if not show_hits(pages, patterns, args):
        print('未命中:', *args.words)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
