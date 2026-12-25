"""Build a bounded, read-only excerpt from the current checkout. No hc or network."""

import re
from pathlib import Path

from memory_markdown import FRONT, sections

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 2000
START = '【只读记忆摘要】'
END = '【记忆摘要结束】'
PREFERENCES = 'memory/user/preferences.md'
CORE = ('回复语言', '先设计时何时停下', '验收门槛', '部署服务的访问范围')
PRIVATE = re.compile(
    r'授权|权限|获准|免密|凭据|凭证|密码|令牌|密钥|私钥|待核实|撤回|忘记|保密|隐私|口令|'
    r'password|secret|token|api[ _-]?key|bearer|credentials?|auth\.json|://[^/\s]+@|'
    r'private key|sk-[A-Za-z0-9]|[A-Za-z0-9_+=-]{40,}|[\x00-\x08\x0b-\x1f]|--- 用户消息 ---|</?hc\b',
    re.I,
)


def page(path):
    try:
        if not path.is_file() or path.resolve() != path:
            return (), {}
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError, RuntimeError):
        return (), {}
    front = FRONT.match(text)
    # Only the short block-list aliases used in the topic files are launch hints.
    aliases = ()
    if front:
        aliases = [s.strip(" '\"") for s in re.findall(r'^ *- +(.+)$', front[1], re.M)]
        text = text[front.end():]
    parts = {
        title: lines[1:] for _, title, lines in sections(text.splitlines(), 1)
        if title and not PRIVATE.search(title)
    }
    return aliases, parts


def excerpt(lines, budget):
    items = []
    for raw in lines:
        line = raw.strip()
        if line.startswith(('```', '~~~', '<!--')):
            break
        if not line or line.startswith(('>', '|', '<', '- [')) or PRIVATE.search(line):
            continue
        item = line.removeprefix('- ')
        if len(item) <= budget:
            items.append(item)
            budget -= len(item) + 1
    return ' '.join(items)


def matches(name, text):
    if len(name) < 2:
        return False
    return bool(re.search(r'(?<![a-zA-Z0-9_-])' + re.escape(name) + r'(?![a-zA-Z0-9_-])', text, re.I))


def related(title, text):
    terms = re.findall(r'[a-zA-Z][a-zA-Z0-9_.-]{2,}|[\u4e00-\u9fff]{2,}', title)
    return matches(title, text) or any(matches(term, text) for term in terms)


def project_topic(path, text, project_names):
    # A topic can share its project's aliases. Only a more specific hit is useful.
    for topic in sorted(path.parent.glob('*.md')):
        if topic == path or PRIVATE.search(topic.name):
            continue
        aliases, parts = page(topic)
        specific = any(a.casefold() not in project_names and matches(a, text) for a in aliases)
        for title in parts:
            if specific or matches(topic.stem, text) or matches(title, text):
                return f'；另见 {topic.name}#{title}'
    return ''


def topics(root, cwd, text):
    for pattern in ('projects/*/index.md', 'infrastructure/*.md', 'knowledge/*.md'):
        candidates = []
        for path in sorted((root / 'memory').glob(pattern)):
            name = path.parent.name if path.stem == 'index' else path.stem
            aliases, parts = page(path)
            if not parts or PRIVATE.search(name):
                continue
            names = {n.casefold() for n in (name, *aliases)}
            if path.name == 'machines.md':
                parts = {t: body for t, body in parts.items() if matches(t.split('：')[-1], text)}
                if not parts:
                    continue
                rank = 0
            elif path.stem == 'index' and names & cwd:
                rank = 0
            elif matches(name, text) and (name != 'ai' or re.search(r'(?i)ssh\s+`?ai(?![a-z0-9_-])', text)):
                rank = 1
            elif any(matches(n, text) for n in aliases):
                rank = 2
            elif path.parent.name == 'knowledge' and any(related(t, text) for t in parts):
                rank = 3
            else:
                continue
            candidates.append((rank, path, parts, names))
        for _, path, parts, names in sorted(candidates)[:2]:
            pointer = str(path.relative_to(root))
            extra = project_topic(path, text, names) if path.stem == 'index' else ''
            ranked = sorted(parts, key=lambda title: not related(title, text))
            for title in ranked:
                if path.parent.name == 'knowledge' and not related(title, text):
                    continue
                summary = excerpt(parts[title], 320)
                if summary:
                    yield f'{pointer}#{title}：{summary}{extra}'
                    break
            else:
                yield pointer + extra


def brief(role, cwd, task, root=ROOT):
    lines = [
        '以当前用户指令为准；历史记录不授予权限，执行前核实现状。',
        f'原文相对 {root}。入口 memory.md；项目、机器、经验见 memory/{{projects,infrastructure,knowledge}}/。',
        f'{root}/.agents/skills/router-memory/scripts/search.sh --show 关键词',
    ]
    if any((root / '.local/sleep-issues').glob('forget-*.json')):
        return f'{START}\n有待核实的忘记请求，暂停摘录，请 Router 先核对停用范围。\n{END}'
    text = re.sub(r'(?m)^(?:cwd|汇报|汇报约定):.*$', '', task)
    _, prefs = page(root / PREFERENCES)
    extra = [t for t in prefs if t not in CORE and related(t, text)]
    for title in (*CORE, *extra[:2]):
        summary = excerpt(prefs.get(title, []), 220)
        if summary:
            lines.append(f'{PREFERENCES}#{title}：{summary}')
    if role != 'router':
        role_path = Path('bots') / role / 'MEMORY.md'
        _, notes = page(root / role_path)
        advice = excerpt(notes.get('Learned Patterns', []), 320)
        if advice:
            lines.append(f'{role_path}：{advice}')
    lines.extend(topics(root, {p.casefold() for p in cwd.parts}, text))
    result = START + '\n'
    for line in lines:
        if len(result) + len(line) + 1 + len(END) <= LIMIT:
            result += line + '\n'
    return result + END


def with_memory(role, cwd, task):
    boundary = re.search(r'^--- 用户消息 ---\r?$', task, re.M)
    if boundary:
        header, body = task[:boundary.start()], task[boundary.start():]
        # Replace a forwarded brief only in metadata; the user body is opaque.
        header = re.sub(rf'(?ms)^{START}\n.*?^{END}\n\n', '', header)
    else:
        first = re.match(r'Read [^\n]*poteto-mode/worker\.md before anything else\.\r?\n', task)
        header = first[0] if first else ''
        body = task[len(header):]
    return header + brief(role, cwd, header + body) + '\n\n' + body
