#!/usr/bin/env python3
"""Structural and contract linter for hc-bot workspace rules."""

from __future__ import annotations

import ast
import datetime
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from memory_status import ACTIVE_STATUSES, task_directory

REQUIRED_SOUL_SECTIONS = (
    "## Identity & Scope",
    "## Boundaries (Do NOT)",
    "## Operating SOP",
    "## Verification & Reporting",
)
PROTOCOL_REF = "~/chat/hc-bot/bots/_shared/protocol.md"
MEMORY_DIR_TYPE_MAP: dict[str, set[str]] = {
    "infrastructure": {"infrastructure"},
    "projects": {"project"},
    "knowledge": {"knowledge"},
    "user": {"user"},
}
TOPIC_KEYS = {"type", "keywords", "verified", "source"}
BOT_MEMORY_MAX_LINES = 80
ROLE_SKILL_BINDINGS: dict[str, tuple[str, ...]] = {
    "architect": ("skills/architect/SKILL.md", "playbooks/prototype.md"),
    "reviewer": ("skills/interrogate/SKILL.md", "skills/no-comments/SKILL.md"),
    "curator": ("skills/unslop/SKILL.md", "skills/technical-writing/SKILL.md"),
    "builder": ("skills/tdd/SKILL.md",),
}
PROTOCOL_REQUIRED_MARKERS = (
    "poteto-mode/worker.md",
    "实测",
    "推断",
    "猜测",
)
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class UniqueLoader(yaml.SafeLoader):
    pass


def mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise ValueError(f"duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)


def parse_frontmatter(path: Path) -> tuple[dict[str, Any] | None, str, str | None]:
    """Return (frontmatter_dict, body, error_message)."""
    return parse_text(path, path.read_text(encoding="utf-8"), yaml.SafeLoader)


def parse_text(path: Path, text: str, loader: type[yaml.SafeLoader]) -> tuple[dict[str, Any] | None, str, str | None]:
    if not text.startswith("---\n"):
        return None, text, f"{path}: missing YAML frontmatter"
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text, f"{path}: unterminated YAML frontmatter"
    raw_yaml = text[4:end]
    body = text[end + 5 :]
    try:
        data = yaml.load(raw_yaml, Loader=loader)
    except (yaml.YAMLError, TypeError, ValueError) as exc:
        return None, body, f"{path}: invalid YAML frontmatter: {exc}"
    if not isinstance(data, dict):
        return None, body, f"{path}: frontmatter must be a mapping"
    return data, body, None


def check_bot_memory_caps(root: Path) -> list[str]:
    errors: list[str] = []
    for mem_file in sorted((root / "bots").glob("*/MEMORY.md")):
        lines = mem_file.read_text(encoding="utf-8").splitlines()
        if len(lines) > BOT_MEMORY_MAX_LINES:
            errors.append(
                f"{mem_file.relative_to(root)}: {len(lines)} lines exceeds cap of {BOT_MEMORY_MAX_LINES}"
            )
    return errors


def check_bot_souls(root: Path) -> list[str]:
    errors: list[str] = []
    for soul_file in sorted((root / "bots").glob("*/SOUL.md")):
        if soul_file.parent.name == "_shared":
            continue
        text = soul_file.read_text(encoding="utf-8")
        rel = soul_file.relative_to(root)
        for section in REQUIRED_SOUL_SECTIONS:
            if section not in text:
                errors.append(f"{rel}: missing required section '{section}'")
        if PROTOCOL_REF not in text:
            errors.append(f"{rel}: missing reference to '{PROTOCOL_REF}'")
        for marker in ROLE_SKILL_BINDINGS.get(soul_file.parent.name, ()):
            if marker not in text:
                errors.append(f"{rel}: missing bound skill reference '{marker}'")
    protocol_path = root / "bots" / "_shared" / "protocol.md"
    if protocol_path.exists():
        protocol_text = protocol_path.read_text(encoding="utf-8")
        for marker in PROTOCOL_REQUIRED_MARKERS:
            if marker not in protocol_text:
                errors.append(f"bots/_shared/protocol.md: missing required contract marker '{marker}'")
    return errors


def check_skill_frontmatter(root: Path) -> list[str]:
    errors: list[str] = []
    for skill_file in sorted((root / ".agents" / "skills").glob("*/SKILL.md")):
        rel = skill_file.relative_to(root)
        fm, _, err = parse_frontmatter(skill_file)
        if err:
            errors.append(f"{rel}: {err.split(': ', 1)[1]}")
            continue
        assert fm is not None
        expected_name = skill_file.parent.name
        if fm.get("name") != expected_name:
            errors.append(f"{rel}: frontmatter 'name' must be '{expected_name}', got {fm.get('name')!r}")
        desc = fm.get("description")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"{rel}: frontmatter 'description' must be a non-empty string")
    return errors


def _expected_topic_types(memory_root: Path, md_file: Path) -> set[str] | None:
    rel = md_file.relative_to(memory_root)
    top_dir = rel.parts[0]
    return MEMORY_DIR_TYPE_MAP.get(top_dir)


def _valid_verified(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, datetime.date):
        return True
    if isinstance(value, str) and DATE_RE.match(value):
        return True
    return False


def check_memory_topics(root: Path) -> list[str]:
    errors: list[str] = []
    memory_root = root / "memory"
    if not memory_root.exists():
        return errors
    for md_file in sorted(memory_root.rglob("*.md")):
        if "active-tasks" in md_file.relative_to(memory_root).parts:
            continue
        if md_file.is_symlink() and md_file.parent == memory_root / "environment":
            if not md_file.is_file() or not md_file.resolve().is_relative_to(memory_root.resolve()):
                errors.append(f"{md_file}: broken compatibility link")
            continue
        errors.extend(check_topic(root, md_file, md_file.read_text(encoding="utf-8")))
    return errors


def check_topic(root: Path, md_file: Path, raw_text: str) -> list[str]:
    errors = []
    memory_root = root / "memory"
    rel = md_file.relative_to(root)
    fm, _, err = parse_text(md_file, raw_text, UniqueLoader)
    if err:
        errors.append(f"{rel}: {err.split(': ', 1)[1]}")
        return errors
    assert fm is not None
    keys = set(fm.keys())
    if keys != TOPIC_KEYS:
        errors.append(
            f"{rel}: frontmatter keys must be exactly {sorted(TOPIC_KEYS)}, got {sorted(keys, key=str)}"
        )
    expected_types = _expected_topic_types(memory_root, md_file)
    if not expected_types:
        errors.append(f"{rel}: unknown topic directory")
    elif (not isinstance(fm.get("type"), str) or fm["type"] not in expected_types):
        errors.append(f"{rel}: type must be one of {sorted(expected_types)}, got {fm.get('type')!r}")
    keywords = fm.get("keywords")
    if not isinstance(keywords, list) or not keywords or not all(isinstance(k, str) and k.strip() for k in keywords):
        errors.append(f"{rel}: 'keywords' must be a non-empty list of strings")
    if not _valid_verified(fm.get("verified")):
        errors.append(f"{rel}: 'verified' must be null or YYYY-MM-DD, got {fm.get('verified')!r}")
    source = fm.get("source")
    if not isinstance(source, str) or not source.strip():
        errors.append(f"{rel}: 'source' must be a non-empty string")
    if "~/.local/state/agents/tmp" in raw_text or "/.local/state/agents/tmp" in raw_text:
        # disk.md explicitly documents historical cleanup of ~/.local/state/agents/tmp
        if rel.as_posix() != "memory/infrastructure/disk.md":
            errors.append(f"{rel}: contains unmigrated '.local/state/agents/tmp' path")
    return errors


def check_active_tasks(root: Path) -> list[str]:
    errors: list[str] = []
    try:
        active_dir = task_directory(root)
    except ValueError as exc:
        return [str(exc)]
    if not active_dir.exists():
        return errors
    for task_file in sorted(active_dir.glob("*.md")):
        rel = task_file.relative_to(root)
        fm, _, err = parse_frontmatter(task_file)
        if err:
            errors.append(f"{rel}: {err.split(': ', 1)[1]}")
            continue
        assert fm is not None
        if fm.get("id") != task_file.stem:
            errors.append(f"{rel}: 'id' must match filename '{task_file.stem}', got {fm.get('id')!r}")
        if fm.get("type") != "active":
            errors.append(f"{rel}: 'type' must be 'active', got {fm.get('type')!r}")
        if fm.get("status") not in ACTIVE_STATUSES:
            errors.append(f"{rel}: 'status' must be one of {sorted(ACTIVE_STATUSES)}, got {fm.get('status')!r}")
        if not isinstance(fm.get("workers"), list):
            errors.append(f"{rel}: 'workers' must be a list")
        if not isinstance(fm.get("keywords"), list):
            errors.append(f"{rel}: 'keywords' must be a list")
    return errors


def check_markdown_links(root: Path) -> list[str]:
    errors: list[str] = []
    targets: list[Path] = []
    for name in ("AGENTS.md", "memory.md"):
        candidate = root / name
        if candidate.exists():
            targets.append(candidate)
    for sub in ("bots", ".agents/skills"):
        sub_dir = root / sub
        if sub_dir.exists():
            targets.extend(sorted(sub_dir.rglob("*.md")))

    targets.extend(p for p in (root / "memory").rglob("*.md")
                   if "active-tasks" not in p.relative_to(root).parts and p.is_file()
                   and p.resolve().is_relative_to(root / "memory"))
    for md_file in targets:
        rel = md_file.relative_to(root)
        in_fence = False
        for lineno, line in enumerate(md_file.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for match in LINK_RE.finditer(line):
                link = match.group(1)
                if link.startswith(("http://", "https://", "mailto:", "#", "conversation://", "file://", "~/", "/")):
                    continue
                target_path_str = link.split("#", 1)[0]
                if not target_path_str:
                    continue
                resolved = (md_file.parent / target_path_str).resolve()
                if not resolved.exists():
                    errors.append(f"{rel}:{lineno}: broken link '{link}'")
    return errors


def check_test_linearity(root: Path) -> list[str]:
    errors: list[str] = []
    test_files: list[Path] = []
    for base in (root / ".agents" / "skills", root / "tests"):
        if base.exists():
            test_files.extend(sorted(base.rglob("test_*.py")))
    for tf in test_files:
        rel = tf.relative_to(root)
        tree = ast.parse(tf.read_text(encoding="utf-8"), filename=str(tf))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                for inner in ast.walk(node):
                    if isinstance(inner, ast.If):
                        errors.append(f"{rel}:{inner.lineno}: 'if' branch forbidden inside {node.name}")
                    elif isinstance(inner, ast.Try):
                        errors.append(f"{rel}:{inner.lineno}: 'try/except' forbidden inside {node.name}")
    return errors


def check_retired_refs(root: Path) -> list[str]:
    errors: list[str] = []
    for folder in ("bots", ".agents/skills"):
        base = root / folder
        if not base.exists():
            continue
        for md_file in sorted(base.rglob("*.md")):
            if "clean-defensive-wording" in md_file.read_text(encoding="utf-8"):
                errors.append(f"{md_file.relative_to(root)}: references retired skill 'clean-defensive-wording'")
    return errors


def run_all_checks(root: Path) -> list[str]:
    checks = (
        check_bot_memory_caps,
        check_bot_souls,
        check_skill_frontmatter,
        check_memory_topics,
        check_active_tasks,
        check_markdown_links,
        check_test_linearity,
        check_retired_refs,
    )
    errors: list[str] = []
    for check in checks:
        errors.extend(check(root))
    return errors


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    errors = run_all_checks(root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"OK: all hc-bot structural checks passed ({root})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
