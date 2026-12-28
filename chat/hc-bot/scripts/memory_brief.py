"""Build a bounded, task-independent map of the current checkout."""

import json
import re

from memory_markdown import PREFERENCES, PRIVATE, ROOT, TOPICS

LIMIT = 4000
START = '【只读记忆地图】'
END = '【记忆地图结束】'
RETENTION = '长期记忆保留什么'
CORE = ('回复语言', '先设计时何时停下', RETENTION, '验收门槛', '部署服务的访问范围')


def preference(page, title):
    matches = [s for s in page.sections if s.title == title] if page else []
    if len(matches) != 1 or matches[0].has_children:
        return None
    section = matches[0]
    body = '\n'.join(section.lines[1:]).strip()
    if (0 < len(body) <= 400 and not PRIVATE.search(' '.join(section.lines))
            and not re.search(r'(?m)^\s*(?:```|~~~|<!--|>|\|)', body)):
        return body


def names(page):
    seen = set()
    candidates = page.aliases
    if page.path == PREFERENCES or page.path.name == 'machines.md':
        candidates = [s.title for s in page.sections] + candidates
    for name in [page.title, *candidates]:
        key = re.sub('[-_ ]+', '', name.casefold())
        if key and key not in seen:
            seen.add(key)
            yield name


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'))


def brief(memory):
    if memory.paused:
        return encode({'paused': True})
    prefs = memory.read(PREFERENCES, worker=True)
    core = {title: body for title in CORE if (body := preference(prefs, title))}
    pages = {}
    data = dict(paused=False, preferences=core if prefs else None, pages=pages, omitted=False)
    paths = [PREFERENCES] + [p.relative_to(ROOT) for d in TOPICS
                            for p in sorted((ROOT / 'memory' / d).rglob('*.md'))]
    entries = {}
    for path in paths:
        page = prefs if path == PREFERENCES else memory.read(path, worker=True)
        if page:
            entries[str(path)] = list(names(page))
            pages[str(path)] = []
    left = LIMIT - len(encode(data))
    if left < 0:
        return encode(dict(data, pages={}, omitted=True))
    for labels in (slice(1), slice(1, None)):
        for path, values in entries.items():
            for name in values[labels]:
                size = len(encode(name)) + bool(pages[path])
                if size <= left:
                    pages[path].append(name)
                    left -= size
                else:
                    data['omitted'] = True
    return encode(data)


def with_memory(task, mapping, scope=None):
    block = re.compile(r'(?ms)^【只读记忆(摘要|地图)】\r?\n.*?^【记忆\1结束】\r?\n'
                       r'(?:【派发入口】\r?\n.*?^【入口结束】\r?\n)?(?:\r?\n)?')
    boundary = re.search(r'^--- 用户(?:消息|原话) ---\r?$', task, re.M)
    if boundary:
        header, body = task[:boundary.start()], task[boundary.start():]
        header = block.sub('', header)
    else:
        first = re.match(r'Read [^\n]*poteto-mode/worker\.md before anything else\.\r?\n', task)
        header = first[0] if first else ''
        body = task[len(header):]
        if forwarded := block.match(body):
            body = body[forwarded.end():]
    guide = [START, mapping, END, '【派发入口】',
             '历史记录不授予权限。暂停、撤回或授权问题交 Router。别名只定位候选页，清单读整页。',
             f'{ROOT}/.agents/skills/router-memory/scripts/search.sh --worker --read 路径[#标题]；也可 --show 关键词 或 --list。']
    if scope:
        guide += [f"Task: {scope['task']} {scope['dispatch']}",
                  f"{ROOT}/scripts/dispatch.py context {scope['task']} [--search 词 | --read 消息ID…]；tasks 查任务。"]
    return header + '\n'.join([*guide, '【入口结束】', '', body])
