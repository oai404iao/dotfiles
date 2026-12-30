import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/router-retro/scripts/collect_sessions.py"


def _show(home: Path, query: str, source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "show", query, "--source", source, "--format", "json"],
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
    )


def test_show_pi_reads_events_by_id_prefix(tmp_path: Path) -> None:
    sessions = tmp_path / ".local/state/pi/agent/sessions"
    sessions.mkdir(parents=True)
    records = [
        {"type": "session", "id": "pi-session"},
        {"type": "message", "message": {"role": "user", "content": "Fixture message"}},
    ]
    (sessions / "2026-01-01_pi-session.jsonl").write_text(
        "\n".join(json.dumps(record) for record in records), encoding="utf-8",
    )

    result = _show(tmp_path, "pi-sess", "pi")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["session"]["id"] == "pi-session"
    assert payload["session"]["source"] == "pi"
    assert payload["events"][0]["content"] == "Fixture message"


def test_show_pi_uses_unique_header_not_stale_filename(tmp_path):
    folder = tmp_path / '.local/state/pi/agent/sessions'
    folder.mkdir(parents=True)
    path = folder / 'date_old.jsonl'
    header = json.dumps(dict(type='session', id='actual'))
    record = json.dumps(dict(type='message', message=dict(role='user', content='sample')))
    path.write_text(header + '\n' + record + '\n')
    result = _show(tmp_path, 'actual', 'pi')
    assert result.returncode == 0
    assert json.loads(result.stdout)['events'][0]['line'] == 2
    assert _show(tmp_path, 'old', 'pi').returncode == 1
    duplicate = folder / 'date_actual.jsonl'
    duplicate.write_text(path.read_text())
    assert _show(tmp_path, 'actual', 'pi').returncode == 1
    duplicate.unlink()
    path.write_text(path.read_text() + header + '\n')
    assert _show(tmp_path, 'actual', 'pi').returncode == 1


def test_show_agy_reads_exact_id_and_rejects_ambiguous_prefix(tmp_path: Path) -> None:
    conversations = tmp_path / ".gemini/antigravity-cli/conversations"
    conversations.mkdir(parents=True)
    with closing(sqlite3.connect(conversations / "agy-session.db")) as db:
        db.executescript("""
            CREATE TABLE trajectory_meta (cascade_id TEXT);
            INSERT INTO trajectory_meta VALUES ('agy-session');
            CREATE TABLE trajectory_metadata_blob (id TEXT, data BLOB);
            CREATE TABLE steps (idx INTEGER, step_type INTEGER, status INTEGER,
                                metadata BLOB, step_payload BLOB, error_details BLOB);
            INSERT INTO steps (idx, step_type, status) VALUES (1, 14, 3);
        """)
    (conversations / "agy-session-other.db").touch()

    exact = _show(tmp_path, "agy-session", "agy")
    ambiguous = _show(tmp_path, "agy-sess", "all")

    assert exact.returncode == 0, exact.stderr
    payload = json.loads(exact.stdout)
    assert payload["session"]["id"] == "agy-session"
    assert payload["session"]["source"] == "agy"
    assert payload["events"][0]["role"] == "user"
    assert ambiguous.returncode == 1
    assert "匹配到多个会话" in ambiguous.stderr


def test_show_reports_missing_session(tmp_path: Path) -> None:
    result = _show(tmp_path, "missing", "all")

    assert result.returncode == 1
    assert "未找到前缀" in result.stderr


def test_lessons_hide_tools_and_sensitive_text(tmp_path):
    folder = tmp_path / '.local/state/pi/agent/sessions'
    folder.mkdir(parents=True)
    messages = [dict(role='assistant', content=[dict(type='text', text=text),
                dict(type='toolCall', name='bash', arguments={'command': 'private'})])
                for text in ['旧版不支持', '根因 password=private', 'private']]
    (folder / 'sample.jsonl').write_text('\n'.join(json.dumps(dict(type='message', message=m)) for m in messages))
    out = subprocess.check_output([sys.executable, str(SCRIPT), 'show', 'sample', '--source', 'pi',
                                   '--lessons', '--full', '--format', 'json'], env={**os.environ, 'HOME': str(tmp_path)})
    assert b'private' not in out
    assert [(e['line'], e['content'], e['redacted']) for e in json.loads(out)['events']] == [
        (1, '旧版不支持', False), (2, '', True)]
