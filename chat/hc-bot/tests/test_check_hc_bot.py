"""Tests for scripts/check_hc_bot.py structural and contract checks."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_hc_bot  # noqa: E402


def _make_valid_workspace(tmp: Path) -> Path:
    (tmp / "AGENTS.md").write_text("# Root\nSee [protocol](bots/_shared/protocol.md).\n", encoding="utf-8")
    (tmp / "memory.md").write_text("# Memory\n", encoding="utf-8")
    (tmp / "bots" / "_shared").mkdir(parents=True)
    (tmp / "bots" / "_shared" / "protocol.md").write_text(
        "# Protocol\nRead `~/.agents/skills/poteto-mode/worker.md` before delegation.\n"
        "汇报时区分实测、推断和猜测。\n",
        encoding="utf-8",
    )

    role_dir = tmp / "bots" / "builder"
    role_dir.mkdir(parents=True)
    (role_dir / "MEMORY.md").write_text("- item 1\n", encoding="utf-8")
    (role_dir / "SOUL.md").write_text(
        "# builder SOUL\n\n"
        "## Identity & Scope\n- Role\n\n"
        "## Boundaries (Do NOT)\n- No\n\n"
        "## Operating SOP\n1. Follow `~/.agents/skills/tdd/SKILL.md` for bug fixes.\n\n"
        "## Verification & Reporting\n- Follow `~/chat/hc-bot/bots/_shared/protocol.md`.\n",
        encoding="utf-8",
    )

    skill_dir = tmp / ".agents" / "skills" / "demo-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: \"Demo: skill\"\n---\n# Demo\n",
        encoding="utf-8",
    )

    svc_dir = tmp / "memory" / "infrastructure"
    svc_dir.mkdir(parents=True)
    (svc_dir / "svc.md").write_text(
        "---\ntype: infrastructure\nkeywords:\n- svc\nverified: 2026-12-01\nsource: hc\n---\n# Svc\n",
        encoding="utf-8",
    )

    active_dir = tmp / ".local" / "tasks"
    active_dir.mkdir(parents=True)
    (active_dir / "task-abc.md").write_text(
        "---\nid: task-abc\ntype: active\nrouter: t1\nworkers:\n- t2\nstatus: working\nkeywords:\n- demo\nverified: null\nsource: user\n---\n# Task\n",
        encoding="utf-8",
    )
    return tmp


def test_real_workspace_passes() -> None:
    assert check_hc_bot.run_all_checks(ROOT) == []


def test_valid_synthetic_workspace_passes(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    assert check_hc_bot.run_all_checks(ws) == []


def test_rejects_bot_memory_over_80_lines(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / "bots" / "builder" / "MEMORY.md").write_text("\n".join(["line"] * 81), encoding="utf-8")
    errors = check_hc_bot.check_bot_memory_caps(ws)
    assert len(errors) == 1
    assert "exceeds cap of 80" in errors[0]


def test_rejects_soul_missing_section_or_protocol(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / "bots" / "builder" / "SOUL.md").write_text("# builder\n## Identity & Scope\n", encoding="utf-8")
    errors = check_hc_bot.check_bot_souls(ws)
    assert any("missing required section" in e for e in errors)
    assert any("protocol.md" in e for e in errors)


def test_rejects_invalid_skill_frontmatter(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / ".agents" / "skills" / "demo-skill" / "SKILL.md").write_text(
        "---\nname: wrong-name\ndescription: \"\"\n---\n",
        encoding="utf-8",
    )
    errors = check_hc_bot.check_skill_frontmatter(ws)
    assert any("must be 'demo-skill'" in e for e in errors)
    assert any("non-empty string" in e for e in errors)


def test_rejects_memory_topic_violations(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / "memory" / "infrastructure" / "svc.md").write_text(
        "---\ntype: project\nkeywords: []\nverified: bad\nsource: \"\"\nextra: 1\n---\n"
        "See ~/.local/state/agents/tmp/out.md\n",
        encoding="utf-8",
    )
    errors = check_hc_bot.check_memory_topics(ws)
    assert any("frontmatter keys must be exactly" in e for e in errors)
    assert any("type must be one of" in e for e in errors)
    assert any("non-empty list" in e for e in errors)
    assert any("YYYY-MM-DD" in e for e in errors)
    assert any("unmigrated" in e for e in errors)


def test_rejects_active_task_violations(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / ".local" / "tasks" / "task-abc.md").write_text(
        "---\nid: task-other\ntype: project\nworkers: t2\nstatus: bogus\nkeywords: demo\n---\n",
        encoding="utf-8",
    )
    errors = check_hc_bot.check_active_tasks(ws)
    assert any("must match filename" in e for e in errors)
    assert any("must be 'active'" in e for e in errors)
    assert any("must be one of" in e for e in errors)
    assert any("'workers' must be a list" in e for e in errors)
    assert any("'keywords' must be a list" in e for e in errors)


def test_rejects_broken_markdown_link(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / "AGENTS.md").write_text("See [missing](bots/missing.md).\n", encoding="utf-8")
    errors = check_hc_bot.check_markdown_links(ws)
    assert len(errors) == 1
    assert "broken link 'bots/missing.md'" in errors[0]


def test_rejects_non_linear_test_branches(tmp_path: Path) -> None:
    ws = _make_valid_workspace(tmp_path)
    (ws / "tests").mkdir()
    (ws / "tests" / "test_bad.py").write_text(
        "def test_branch() -> None:\n    if True:\n        assert True\n",
        encoding="utf-8",
    )
    errors = check_hc_bot.check_test_linearity(ws)
    assert len(errors) == 1
    assert "'if' branch forbidden" in errors[0]
