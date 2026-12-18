#!/usr/bin/env python3
"""Dispatch scheduled memory work to dedicated local Pi Routers."""

import argparse
import fcntl
import json
import os
import re
import secrets
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.local/cron.json'
TASKS = ('sleep', 'deep-sleep')
TZ = ZoneInfo('Asia/Singapore')


def hc(command, *args):
    proc = subprocess.run(['hc', command, '--json', *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=90)
    if proc.returncode:
        if (command == 'get' and proc.returncode == 3 and
                json.loads(proc.stderr)['error']['kind'] == 'not_found'):
            return None
        raise RuntimeError(f'hc {command}: {proc.stderr.strip() or proc.returncode}')
    result = json.loads(proc.stdout)
    if not isinstance(result, dict):
        raise ValueError(f'invalid hc {command} response')
    return result


def router_space(target):
    try:
        app = subprocess.run(['herdr-app', 'ls'], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        app = None
    if app and app.returncode == 0:
        local = [s for s in json.loads(app.stdout)['spaces'] if s['machine'] is None]
        for space in local:
            if target and any(p['terminal'] == target['address'] for tab in space.get('tabs', [])
                              for p in tab['terminals']):
                return space['id']
        spaces = {s['id'] for s in local if s['name'] == 'hc-bot'}
    else:
        # A closed window leaves its local pane labels on live core terminals.
        spaces = set()
        for row in hc('ls')['terminals']:
            if '/' in row['address'] or not (row.get('where') or '').startswith('hc-bot / '):
                continue
            owner = hc('get', row['address'])
            if owner and owner['labels'].get('herdr.space'):
                spaces.add(owner['labels']['herdr.space'])
    if len(spaces) != 1:
        raise RuntimeError('cannot identify a unique local hc-bot space')
    return spaces.pop()


def inspect(task, address):
    if not re.fullmatch(r't[a-z0-9]+', address):
        raise ValueError('expected local terminal ID')
    info = hc('get', address)
    if info is None or info['state'] == 'finished':
        return None
    if (info['state'] != 'live' or info['address'] != address or
            info['name'] != f'cron-{task}' or info['cwd'] != str(ROOT) or
            info['parent'] is not None or info['template'] is not None or
            info['argv'] != ['pi']):
        raise RuntimeError(f'{address}: unexpected Router identity')
    return info


def status(info):
    report = info['status'] or {}
    if report.get('app') != 'pi':
        return None
    return report['state']


def dispatch(data, task, now, log):
    since = data.get('last_success') or data.setdefault('since', (now - timedelta(days=1)).isoformat())
    if datetime.fromisoformat(since) >= now:
        raise ValueError('invalid window')
    bindings = data.setdefault('tasks', {})
    target = None
    for name, address in bindings.items():
        info = inspect(name, address)
        if info and status(info) not in ('idle', 'done'):
            raise RuntimeError(f'{address}: {status(info)}')
        if name == task:
            target = info
    labels = []
    try:
        space = router_space(target)
        if not isinstance(space, str) or not space or '/' in space:
            raise ValueError('invalid local space ID')
        label = f'herdr.space={space}'
        if not target:
            labels = ['--label', label]
        elif target.get('labels', {}).get('herdr.space') != space:
            hc('label', target['address'], label)
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(now.isoformat(), task, 'visibility degraded:', exc, file=log)
    if not target:
        address = hc('run', '--bg', '--no-parent', '--cwd', ROOT,
                     '--name', f'cron-{task}', *labels, '--', 'pi')['address']
        bindings[task] = address
        hc('wait', '--timeout', '45', address)
    else:
        address = target['address']
    info = inspect(task, address)
    if not info or status(info) not in ('idle', 'done'):
        raise RuntimeError(f'{address}: not ready')
    if target and (target['turn'], status(target)) != (info['turn'], status(info)):
        raise RuntimeError(f'{address}: changed before send')
    token = secrets.token_hex(12)
    until = now.isoformat()
    weekly = ('增量落盘核实后按 Skill 用 scripts/deep_sleep.py 清点整库、按问题独读、先盲答再审、跨批对照并 check。'
              '周检缺报、未核实或失败都不回执。' if task == 'deep-sleep' else '')
    prompt = (f'你是 hc-bot 专用定时 Router。按 .agents/skills/router-memory-sleep/SKILL.md '
              f'无人值守边界执行 {task}，采集参数 --since {since} --until {until}。'
              '按 Skill 用 scripts/sleep_fanout.py 分类别独立通读同批脱敏原文，查重后用 --review 按类复核。'
              '不得用单人摘要、补提或混提替代。核齐每类每块和转交回执后按页受控写入。'
              f'{weekly}'
              '禁止删除、改规则或授权。仅全部成功后，最后一步在仓库根目录运行 '
              f'uv run --no-project python scripts/cron.py {task} --success {token}。'
              '失败、部分完成、待决阻塞均不执行回执。')
    # hc 0.1.23 has no --if done. Recheck above and never retry a send.
    guard = ['--if', 'idle'] if status(info) == 'idle' else []
    data.pop('pending', None)
    receipt = hc('send', *guard, address, prompt)
    if (receipt.get('started') is not True or receipt['turn'] != info['turn'] or
            receipt.get('status') != status(info)):
        raise RuntimeError(f'{address}: unconfirmed start {receipt}')
    data['pending'] = dict(task=task, token=token, until=until, turn=info['turn'])
    return f'{address} started {since} .. {until}'


def success(data, task, token):
    pending = data.get('pending', {})
    address = data['tasks'][task]
    if (pending.get('token') != token or pending['task'] != task or
            os.getenv('HC_TERMINAL_ID') != address):
        raise ValueError('invalid success receipt')
    info = inspect(task, address)
    if not info or status(info) != 'working' or info['turn'] != pending['turn']:
        raise ValueError('not the dispatched turn')
    data['last_success'] = pending['until']
    del data['pending']
    return f'{address} success through {pending["until"]}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task', choices=TASKS)
    parser.add_argument('--success')
    args = parser.parse_args()
    STATE.parent.mkdir(mode=0o700, exist_ok=True)
    now = datetime.now(TZ).replace(microsecond=0)
    with STATE.with_suffix('.lock').open('a') as lock, STATE.with_suffix('.log').open('a') as log:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if args.success else fcntl.LOCK_NB))
            data = json.loads(STATE.read_text()) if STATE.exists() else {}
            try:
                if args.success:
                    result = success(data, args.task, args.success)
                else:
                    result = dispatch(data, args.task, now, log)
            finally:
                tmp = STATE.with_suffix('.new')
                tmp.write_text(json.dumps(data, indent=2) + '\n')
                tmp.replace(STATE)
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, KeyError, TypeError) as exc:
            print(now.isoformat(), args.task, 'skip', exc, file=log)
            return 1
        print(now.isoformat(), args.task, result, file=log)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
