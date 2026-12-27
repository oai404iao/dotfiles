"""Build a bounded, task-independent map of the current checkout."""

import re

from memory_markdown import PAUSED, PREFERENCES, PRIVATE, ROOT, TOPICS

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


def brief(memory):
    if memory.paused:
        return f'{START}\n{PAUSED}\n{END}'
    lines = [
        START,
        '以当前指令为准。历史记录不授予权限，现状须实查，撤回和授权由 Router 核实。',
        '先用完整偏好；别名只定位候选页，具体事实按需读原文。清单读整页，歧义先问。',
        f'基准目录 {ROOT}，memory.md 为 Router 入口。用以下命令读取，勿绕过停用检查：',
        f'{ROOT}/.agents/skills/router-memory/scripts/search.sh --worker --read 路径[#标题]',
        '无明确入口时把 --read 路径换为 --show 关键词…，按名称或别名查；--list 列页。',
    ]
    prefs = memory.read(PREFERENCES, worker=True)
    if prefs:
        for title in CORE:
            if body := preference(prefs, title):
                lines.append(f'{title}：{body}')
    else:
        lines.append('用户偏好不可用，请 Router 核对。')
    paths = [PREFERENCES] + [p.relative_to(ROOT) for d in TOPICS
                            for p in sorted((ROOT / 'memory' / d).rglob('*.md'))]
    entries = []
    for path in paths:
        page = prefs if path == PREFERENCES else memory.read(path, worker=True)
        if page:
            entries.append((str(path), list(names(page))))

    rows = [path + ('：' + labels[0] if labels else '') for path, labels in entries]
    available = LIMIT - len('\n'.join([*lines, END]))
    left = available - sum(len(row) + 1 for row in rows)
    if left < 0:
        rows = ['标题和别名已省略，用 --list 展开。', *(path for path, _ in entries)]
        if sum(len(row) + 1 for row in rows) > available:
            rows = ['省略各目录页名和别名，使用 --list 展开：memory/{user,infrastructure,projects,knowledge}/']
    else:
        for i, (_, labels) in enumerate(entries):
            for name in labels[1:]:
                if len(name) + 1 <= left:
                    rows[i] += '、' + name
                    left -= len(name) + 1
    return '\n'.join([*lines, *rows, END])


def with_memory(task, mapping):
    block = re.compile(r'(?ms)^【只读记忆(摘要|地图)】\r?\n.*?^【记忆\1结束】\r?\n(?:\r?\n)?')
    boundary = re.search(r'^--- 用户消息 ---\r?$', task, re.M)
    if boundary:
        header, body = task[:boundary.start()], task[boundary.start():]
        header = block.sub('', header)
    else:
        first = re.match(r'Read [^\n]*poteto-mode/worker\.md before anything else\.\r?\n', task)
        header = first[0] if first else ''
        body = task[len(header):]
        if forwarded := block.match(body):
            body = body[forwarded.end():]
    return header + mapping + '\n\n' + body
