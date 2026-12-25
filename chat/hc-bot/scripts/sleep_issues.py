"""Private issue records shared by the scheduled memory jobs."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import traceback


AREA = Path(__file__).resolve().parents[1] / '.local/sleep-issues'
ACTIONS = {
    'withdrawal': '不得依赖旧许可，核实原决定和失效范围。',
    'forget': '停用关联内容和派生项，不重建旧值。',
    'discovery': '复核发现初提遗漏。按定位重新核查并独立补提，未经复核不采纳。',
    'missing': '依据不足，不采纳。补证后另核。',
    'conflict': '同条件证据冲突，不采纳。核对原题、改口和反证。',
    'failure': '执行故障，核查影响范围和恢复情况，不能据此推进窗口。',
}
KINDS = ACTIONS.keys() - {'failure'}
GUIDE = '''临时任务取消或收尾只结束该任务，不推断撤权、忘记或长期许可。规则示例不是实际请求。
确有问题时单独返回 {"issue":"withdrawal 或 forget 或 missing 或 conflict","refs":["受影响编号"]}。
依次指明确撤回授权、要求忘记、必要证据不足、同条件证据冲突。列全受影响编号，不抄原文或旧值。'''


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def record(area, kind, source, location, detail=None):
    area.mkdir(mode=0o700, parents=True, exist_ok=True)
    if area.is_symlink() or area.stat().st_mode & 0o077:
        raise PermissionError('expected private issue directory')
    path = area / f'{kind}-{fingerprint(source)}.json'
    data = dict(kind=kind, source=source, location=location, action=ACTIONS[kind],
                created=datetime.now(timezone.utc).isoformat())
    if detail:
        data['detail'] = detail
    with tempfile.NamedTemporaryFile('w', dir=area) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.flush()
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            old = json.loads(path.read_text())
            if old['kind'] != kind or old['source'] != source:
                raise ValueError('inconsistent issue record')
    return path


class DispatchFailure(RuntimeError):
    def __init__(self, address, state):
        safe_state = state if state in ('idle', 'done', 'working', 'blocked', 'error', 'finished') else 'unknown'
        self.detail = dict(terminal=address, state=safe_state)
        super().__init__(f'{address}: {safe_state}')


def failure(area, stage, location, exc):
    frames = traceback.extract_tb(exc.__traceback__)
    trace = [f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in frames]
    detail = exc.detail if isinstance(exc, DispatchFailure) else None
    source = [stage, location, type(exc).__name__]
    if detail:
        source.append(detail)
    record(area, 'failure', source, trace, detail)


@contextmanager
def failures(stage, location, area):
    try:
        yield
    except Exception as exc:
        failure(area, stage, str(location), exc)
        raise


class Issue(Exception):
    def __init__(self, answer, available, discoveries=None):
        self.kind = answer['issue']
        self.refs = answer['refs']
        self.details = discoveries or {}
        if (self.kind not in KINDS or (self.kind == 'discovery') != bool(discoveries)
                or not isinstance(self.refs, list) or not self.refs
                or not set(self.refs) <= set(available)):
            raise ValueError('invalid issue report')
        super().__init__(self.kind)


def excluded(area, sources):
    skip = set()
    for ref, source in sources.items():
        key = fingerprint(source)
        for kind in KINDS:
            path = area / f'{kind}-{key}.json'
            try:
                data = json.loads(path.read_text())
            except FileNotFoundError:
                continue
            if data['kind'] != kind or data['source'] != source or not data['location']:
                raise ValueError('inconsistent issue record')
            skip.add(ref)
    return skip


def isolate(area, folder, sources, issue, rebuild=False):
    rebuild = rebuild or issue.kind in ('withdrawal', 'forget')
    if rebuild:
        (folder / 'scope-changed').touch()
    for ref in issue.refs:
        record(area, issue.kind, sources[ref], [str(folder), ref], issue.details.get(ref))
    if rebuild:
        print('scope changed; rebuild related inputs before continuing')
        raise SystemExit(3)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=(*KINDS, 'failure'))
    parser.add_argument('source', help='stable non-sensitive source locator')
    parser.add_argument('location', help='private evidence or diagnostic location')
    args = parser.parse_args()
    print(record(AREA, args.kind, args.source, args.location))
