"""Read the current Markdown and apply the same exclusions to maps, searches and pages."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

import yaml

from memory_status import LEGACY_TASKS, TASKS, task_directory

ROOT = Path(__file__).resolve().parents[1]
PREFERENCES = Path('memory/user/preferences.md')
TOPICS = ('infrastructure', 'projects', 'knowledge')
FRONT = re.compile(r'\A---\n(.*?)^---[ \t]*(?:\n|$)', re.M | re.S)
HEADING = re.compile(r'^ {0,3}(#{1,6})\s+(.+)')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')
PRIVATE = re.compile(
    r'授权|权限|获准|免密|凭据|凭证|密码|令牌|密钥|私钥|待核实|撤回|忘记|保密|隐私|口令|'
    r'password|secret|token|api[ _-]?key|bearer|credentials?|auth\.json|://[^/\s]+@|'
    r'private key|\bsk-[A-Za-z0-9]|[A-Za-z0-9_+=-]{40,}|[\x00-\x1f]|--- 用户(?:消息|原话) ---|</?hc\b|【.*记忆.*】',
    re.I,
)
SECRET = re.compile(r'(?:密码|密钥|令牌|password|secret|token|api[ _-]?key)\s*[:=：]|bearer\s+\S+|sk-[a-z0-9]{12,}', re.I)
PAUSED = '撤回或忘记范围待核实，暂停记忆读取。请 Router 核对 blocked 和 .local/sleep-issues/。'


@dataclass
class Section:
    start: int
    title: str
    level: int
    lines: list[str]
    has_children: bool = False

    def numbered(self):
        return enumerate(self.lines, self.start)


@dataclass
class Page:
    path: Path
    meta: dict
    sections: list[Section]

    def select(self, title):
        level = None
        for section in self.sections:
            if level is not None and section.level <= level:
                level = None
            if level is None and section.title == title:
                level = section.level
            if not title or level is not None:
                yield section

    @property
    def title(self):
        return next((s.title for s in self.sections if s.title), '')

    @property
    def aliases(self):
        names = self.meta.get('keywords')
        if not isinstance(names, list):
            return []
        return [n.strip() for n in names if isinstance(n, str) and n.strip()]

    @property
    def task(self):
        return self.path.parent in (TASKS, LEGACY_TASKS)


def parse(path, text):
    meta = {}
    start = 1
    if front := FRONT.match(text):
        meta = yaml.safe_load(front[1]) or {}
        if not isinstance(meta, dict):
            raise ValueError('expected Markdown mapping')
        start += text.count('\n', 0, front.end())
        text = text[front.end():]
    elif text.startswith('---\n'):
        raise ValueError('unterminated front matter')
    sections = []
    fence = None
    for number, line in enumerate(text.splitlines(), start):
        if fence:
            if (close := FENCE.match(line)) and close[1].startswith(fence) and not line[close.end():].strip():
                fence = None
        elif match := FENCE.match(line):
            fence = match[1]
        elif heading := HEADING.match(line):
            level = len(heading[1])
            if sections and sections[-1].level < level:
                sections[-1].has_children = True
            sections.append(Section(number, heading[2].strip(), level, []))
        if not sections:
            if not line.strip():
                continue
            sections.append(Section(number, '', 0, []))
        if path.parent == Path('.local/journal') and line.startswith('出处：'):
            line = ''
        sections[-1].lines.append(line)
    return Page(path, meta, sections)


def worker_topic(path):
    return path == PREFERENCES or (
        not PRIVATE.search(str(path)) and any(path.is_relative_to('memory/' + d) for d in TOPICS)
    )


class Memory:
    def __init__(self, root=None):
        self.root = root or ROOT
        self.excluded_tasks = set()
        self.withdrawals = {}
        self.withdrawn_sources = set()
        self.tasks = {}
        self.paused = True
        try:
            issues = self.root / '.local/sleep-issues'
            if issues.resolve() != issues or (issues.exists() and any(
                p.name.startswith(('forget-', 'withdrawal-')) and p.suffix == '.json'
                for p in issues.iterdir()
            )):
                return
            tasks = task_directory(self.root)
            if tasks.resolve() != tasks:
                return
            for file in tasks.iterdir() if tasks.exists() else ():
                if file.suffix != '.md' or file.is_symlink():
                    continue
                path = file.relative_to(self.root)
                text = file.read_text(encoding='utf-8')
                page = parse(path, text)
                if not page.title.startswith('撤回待处理'):
                    self.tasks[path] = page
                    continue
                self.withdrawals[file.name] = sha256(text.encode()).hexdigest()
                self.withdrawn_sources.add(str(page.meta.get('source', '')))
                target = re.search(r'^待处理原文位置：(.+)$', text, re.M)
                if target:
                    location = Path(target[1].strip())
                    if location.parent in (TASKS, LEGACY_TASKS) and location.suffix == '.md':
                        self.excluded_tasks.add(location.stem)
                    elif re.fullmatch(r'task-[\w-]+', str(location)):
                        self.excluded_tasks.add(location.name)
            self.paused = False
        except (OSError, UnicodeError, RuntimeError, ValueError, yaml.YAMLError):
            return

    def read(self, path, *, worker):
        if self.paused or (worker and not worker_topic(path)):
            return None
        if path in self.tasks:
            if path.stem in self.excluded_tasks:
                return None
            page = self.tasks[path]
        else:
            file = self.root / path
            try:
                if file.resolve() != file or not file.is_file():
                    return None
                page = parse(path, file.read_text(encoding='utf-8'))
            except (OSError, UnicodeError, RuntimeError, ValueError, yaml.YAMLError):
                return None
        if not worker:
            return page
        visible = []
        skip = 7
        for section in page.sections:
            if section.level > skip:
                continue
            if PRIVATE.search(section.title) or any(SECRET.search(line) for line in section.lines):
                skip = section.level
                continue
            skip = 7
            visible.append(section)
        if not visible:
            return None
        return Page(path, {'keywords': [name for name in page.aliases if not PRIVATE.search(name)]}, visible)
