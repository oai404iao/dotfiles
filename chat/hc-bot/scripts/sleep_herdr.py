"""Run Sleep and its single-turn Pi jobs in hc, with optional Herdr display."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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


def launch(lock):
    space, tab, placeholder = placement()
    try:
        result = hc('run', '--bg', '--rm', '--no-parent', '--cwd', ROOT, '--name', 'sleep',
                    '--label', 'herdr.space=' + space, '--label', 'herdr.tab=' + tab,
                    '--', sys.executable, '-u', 'scripts/sleep.py', '--run')
        lock.close()
        print('Sleep terminal:', result['address'], flush=True)
        if placeholder:
            wait_for_pane(result['address'])
    finally:
        if placeholder:
            hc('kill', placeholder)
            hc('rm', placeholder)


def working(app, title):
    print(f'\033]7501;state=working:app={app}\007\033]2;{title}\007{title}', flush=True)


def pi(prompt, router):
    role = 'Merger' if router else 'Reader'
    seconds = 3600 if router else 600
    tools = ['--tools', 'read,bash'] if router else ['--no-tools']
    # Anonymous files keep the private prompt and event stream off argv, screen and disk.
    with tempfile.TemporaryFile(dir='/dev/shm') as source, tempfile.TemporaryFile(dir='/dev/shm') as reply:
        source.write(prompt.encode())
        source.flush()
        fd = Path('/proc') / str(os.getpid()) / 'fd'
        result = hc('run', '--bg', '--rm', '--no-notify', '--cwd', ROOT, '--name', 'sleep-' + role.lower(),
                    '--', sys.executable, '-u', __file__, role,
                    fd / str(source.fileno()), fd / str(reply.fileno()),
                    'pi', '-p', '--mode', 'json', '--model', 'openai/gpt-6.3-astra', '--thinking', 'medium',
                    '--no-session', '--no-extensions', '--no-mcp', '--no-skills', '--no-context-files',
                    '--no-prompt-templates', '--no-themes', '--no-approve', *tools)
        address = result['address']
        print(role, address)
        try:
            end = hc('wait', address, '--timeout', str(seconds), timeout=seconds + 10)
            if not end['ended']:
                raise RuntimeError('Pi interrupted')
        except (KeyError, ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            subprocess.run(['hc', 'kill', address], capture_output=True, timeout=10)
            raise
        if end['exit_code'] != 0:
            raise RuntimeError('Pi failed')
        return reply.read().decode()


if __name__ == '__main__':
    os.umask(0o077)
    role, source, reply, *argv = sys.argv[1:]
    working('pi', 'Sleep ' + role)
    with open(source, 'rb') as src, open(reply, 'wb') as dst, open(os.devnull, 'wb') as err:
        os.dup2(src.fileno(), 0)
        os.dup2(dst.fileno(), 1)
        os.dup2(err.fileno(), 2)
    os.execvp(argv[0], argv)
