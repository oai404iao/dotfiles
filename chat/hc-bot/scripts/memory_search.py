# /// script
# dependencies = ["PyYAML"]
# ///
import argparse
from pathlib import Path
import re

import yaml

from memory_status import CLOSED_STATUSES

ROOT = Path(__file__).resolve().parents[1]
FRONT = re.compile(r'\A---\n(.*?)^---[ \t]*(?:\n|$)', re.M | re.S)
HEADING = re.compile(r'^#{1,6}\s+(.+)')
REASONS = ('文件名', '精确别名', '标题', '正文', '元数据', '子串')


def files(expand):
    yield from (ROOT / 'memory').rglob('*.md')
    if expand:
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


def candidates(word, pattern, names, aliases, title, header, lines):
    if word in names:
        yield 0, 1, title
        return
    if word in aliases:
        yield 1, 1, title
        return
    section = title
    for n, line in enumerate(lines, header.count('\n') + 1):
        heading = HEADING.match(line)
        if heading:
            section = heading[1]
        if pattern.search(line):
            yield 2 if heading else 3, n, section
        elif word in line.casefold():
            yield 5, n, section
    if pattern.search(header):
        yield 4, 1, title
    elif word in header.casefold() or any(word in name for name in names):
        yield 5, 1, title


def hits(path, patterns, expand):
    rel = path.relative_to(ROOT)
    text = path.read_text(encoding='utf-8')
    meta, body = read(text)
    task = 'active-tasks' in rel.parts
    if task and not expand and meta.get('status') in CLOSED_STATUSES:
        return
    names = {path.stem.casefold(), path.name.casefold()}
    if path.stem == 'index':
        names.add(path.parent.name.casefold())
    aliases = meta.get('keywords')
    aliases = {str(k).casefold() for k in aliases} if isinstance(aliases, list) else set()
    lines = body.splitlines()
    title = next((m[1] for line in lines if (m := HEADING.match(line))), '')
    header = text[:len(text) - len(body)]
    verified = f"核实日期 {meta['verified']}" if meta.get('verified') else '待核实'
    for word, pattern in patterns.items():
        best = min(candidates(word, pattern, names, aliases, title, header, lines), default=None)
        if best:
            rank, number, section = best
            yield word, (task, rank, rel, number, section, verified)


def main():
    parser = argparse.ArgumentParser(description='按任一关键词检索记忆', allow_abbrev=False)
    parser.add_argument('--all', action='store_true', help='含根入口、角色文件、已结束任务及子串')
    parser.add_argument('words', nargs='*')
    args, literals = parser.parse_known_args()
    args.words.extend(literals)
    if not args.words:
        parser.error('至少需要一个关键词')
    patterns = {}
    for word in args.words:
        literal = re.escape(word)
        if re.fullmatch(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', word):
            literal = rf'(?<![A-Za-z0-9]){literal}(?![A-Za-z0-9])'
        patterns[word.casefold()] = re.compile(literal, re.I)
    matches = [(word, hit) for path in files(args.all) if path.is_file() and not path.is_symlink()
               for word, hit in hits(path, patterns, args.all)]
    direct = {word for word, hit in matches if hit[1] < 5}
    seen = set()
    group = None
    for word, (task, rank, path, number, section, verified) in sorted(matches, key=lambda item: item[1]):
        if path in seen or (rank == 5 and word in direct and not args.all):
            continue
        if group != task:
            print('== 短期任务 ==' if task else '== 长期记忆与入口 ==')
            group = task
        seen.add(path)
        print(f'[{REASONS[rank]}: {word}] {path}:{number}  {section}  [{verified}]')
    if not seen:
        print('未命中:', *args.words)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
