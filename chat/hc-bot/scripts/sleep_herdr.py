"""Start interactive Sleep terminals in hc, with optional Herdr display."""

import json
from pathlib import Path
import subprocess
import sys
import time

from memory_markdown import ROOT

SPACE = '定时任务'
TAB = 'Sleep'
APP_ERRORS = (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError)


def command(*args, timeout=90):
    result = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=timeout)
    return json.loads(result.stdout)


def hc(action, *args, timeout=90):
    return command('hc', action, '--json', *args, timeout=timeout)


def local_id(value):
    if not isinstance(value, str) or not value or '/' in value or '\0' in value:
        raise ValueError('expected local Herdr ID')
    return value


def target(spaces):
    matches = [s for s in spaces if s['machine'] is None and s['name'] == SPACE]
    if not matches:
        return None, None
    space, = matches
    tabs = [t for t in space['tabs'] if t['name'] == TAB]
    tab, = tabs or [None]
    return local_id(space['id']), tab


def app(*args):
    return command('herdr-app', *args, timeout=3)


def placement():
    try:
        space, tab = target(app('ls')['spaces'])
        if tab:
            return space, local_id(tab['id']), None
        # Bound the placeholder's lifetime even if the creation reply is lost.
        args = dict(folder=str(ROOT), focus=False, argv=['sleep', '120'])
        if space:
            created = app('do', 'tab.new', json.dumps(dict(args, name=TAB, space=space)))
        else:
            created = app('do', 'space.new', json.dumps(dict(args, name=SPACE, tab=TAB, machine='')))
        return local_id(created['space']), local_id(created['tab']), local_id(created['terminal'])
    except APP_ERRORS:
        return 'sp-hc-bot-sleep', 'tb-hc-bot-sleep', None


def wait_for_pane(address):
    # Herdr drops an empty tab. Keep the placeholder until adoption or disconnect.
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            _, tab = target(app('ls')['spaces'])
            if not tab or any(p['terminal'] == address for p in tab['terminals']):
                return
        except APP_ERRORS:
            return
        time.sleep(0.1)


def launch(sessions, *, ids=None):
    worker = 'Read ' + str(Path.home() / '.agents/skills/poteto-mode/worker.md') + ' before anything else.'
    guide = '.agents/skills/router-memory-sleep/SKILL.md'
    command = ['pi', '--session-dir', sessions, '--no-extensions', '--no-mcp', '--no-approve',
               '--no-skills', '--no-context-files']
    args = ['--bg', '--rm', '--cwd', ROOT]
    placeholder = None
    if ids:
        prompt = f'你是本轮 Sleep Reader，只按 {guide} 的 Reader 小节执行。分配编号：{" ".join(ids)}。'
    else:
        space, tab, placeholder = placement()
        args += ['--no-parent', '--name', 'sleep-' + sessions.name.lower().replace('.', '-'),
                 '--label', 'herdr.space=' + space, '--label', 'herdr.tab=' + tab]
        prompt = f'你是本轮 Sleep Memory 协调者。只在当前目录按 {guide} 的 Memory 小节执行，不要重新启动 Sleep。'
    try:
        result = hc('run', *args, '--', *command, worker + '\n' + prompt)
        if placeholder:
            wait_for_pane(result['address'])
        return result['address']
    finally:
        if placeholder:
            try:
                hc('kill', placeholder, timeout=3)
                hc('rm', placeholder, timeout=3)
            except APP_ERRORS as exc:
                print('Sleep display cleanup:', placeholder, type(exc).__name__, file=sys.stderr)
