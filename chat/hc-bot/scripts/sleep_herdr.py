"""Put Sleep and its single-turn Pi jobs in the running Herdr window."""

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


def command(*args, timeout=90):
    result = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=timeout)
    return json.loads(result.stdout)


def hc(action, *args, timeout=90):
    return command('hc', action, '--json', *args, timeout=timeout)


def target(spaces, machine):
    matches = [s for s in spaces if s['machine'] == machine and s['name'] == SPACE]
    if not matches:
        return None, None
    space, = matches
    tabs = [t for t in space['tabs'] if t['name'] == TAB]
    tab, = tabs or [None]
    return space['id'], tab


class Window:
    def __init__(self):
        self.prefix = ()
        self.machine = None
        core = command('hc', 'server', 'status', '--json')['core']
        if core['name'] == 'dev':
            self.prefix = ('hc', 'exec', '--on', 'company', '--')
            machines = command(*self.prefix, 'hc', 'machine', 'ls', '--json')['machines']
            self.machine, = [m['name'] for m in machines if m['id'] == core['id'] and m['state'] == 'connected']

    def app(self, *args):
        return command(*self.prefix, 'herdr-app', *args)

    def local(self, address):
        if self.machine:
            machine, address = address.split('/', 1)
            if machine != self.machine:
                raise ValueError('wrong Herdr machine')
        if not address or '/' in address:
            raise ValueError('expected local Herdr ID')
        return address

    def open(self):
        space, tab = target(self.app('ls')['spaces'], self.machine)
        if tab:
            return space, tab['id'], None
        args = dict(folder=str(ROOT), focus=False)
        if space:
            created = self.app('do', 'tab.new', json.dumps(dict(args, name=TAB, space=space)))
        else:
            created = self.app('do', 'space.new', json.dumps(dict(args, name=SPACE, tab=TAB, machine=self.machine or '')))
        return created['space'], created['tab'], self.local(created['terminal'])

    def visible(self, parent, child=None):
        # Herdr adopts labelled terminals asynchronously.
        deadline = time.monotonic() + 10
        while True:
            _, tab = target(self.app('ls')['spaces'], self.machine)
            for pane in tab['terminals'] if tab else ():
                if self.local(pane['terminal']) == parent and (not child or any(
                        self.local(a) == child for a in pane['sub_agents'])):
                    return
            if time.monotonic() >= deadline:
                raise RuntimeError('Sleep not visible in Herdr')
            time.sleep(0.1)


def launch():
    window = Window()
    space, tab, shell = window.open()
    try:
        result = hc('run', '--bg', '--rm', '--no-parent', '--cwd', ROOT, '--name', 'sleep',
                    '--label', 'herdr.space=' + window.local(space), '--label', 'herdr.tab=' + window.local(tab),
                    '--', sys.executable, '-u', 'scripts/sleep.py', '--run')
        window.visible(result['address'])
    finally:
        # Herdr starts a shell when it creates the space or tab.
        if shell:
            hc('kill', shell)
            hc('rm', shell)
    print('Sleep terminal:', result['address'])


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
                    '--', sys.executable, '-u', __file__, os.environ['HC_TERMINAL_ID'], role,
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
    parent, role, source, reply, *argv = sys.argv[1:]
    Window().visible(parent, os.environ['HC_TERMINAL_ID'])
    working('pi', 'Sleep ' + role)
    with open(source, 'rb') as src, open(reply, 'wb') as dst, open(os.devnull, 'wb') as err:
        os.dup2(src.fileno(), 0)
        os.dup2(dst.fileno(), 1)
        os.dup2(err.fileno(), 2)
    os.execvp(argv[0], argv)
