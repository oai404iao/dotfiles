---
name: router-retro
description: "Perform structured retrospectives on Pi, agy, and herdr-core session histories: collect time-windowed telemetry, audit role boundaries and verification scope, extract user/project preferences into router-memory and role MEMORY.md proposals, distill bad-case defect taxonomies, and close the feedback loop on templates, SOUL.md, protocol.md, and skills."
disable-model-invocation: true
---

# Session Retrospective (`router-retro`)

Structured post-mortem and continuous-improvement workflow for multi-agent sessions (`Pi`, `agy`, and `herdr-core`). Designed to detect `role boundary` drift, `regression scope` inflation, `confirmation bias`, and harness friction—and convert findings into durable `harness-level guardrails`, template updates, and tiered memory entries.

## Five-Phase Retrospective Workflow

Execute the following phases in order:

### 1. Read-Only Telemetry Collection

- Define the target time window (`--since`, `--until`, or `--hours`).
- Run `scripts/collect_sessions.py` to gather read-only summaries and lightweight signals from Pi JSONL logs, agy SQLite `.db` files, and `herdr-core` terminal state.
- Supplement selectively with `hc ls --all --json`, `hc read <address>` (for abnormal exits or key handoffs), and target repository `git log`.
- **Context budget discipline**: Keep total analysis context strictly below `200k` tokens. Feed only the collector digest, targeted `hc read` excerpts, and report paths to the analyzer—never raw multi-megabyte `.jsonl` transcripts.

### 2. Role-Based Execution Audit

Evaluate each agent against `~/chat/hc-bot/bots/_shared/protocol.md`, `bots/<role>/SOUL.md`, and `AGENTS.md`:

- **Orchestrator**: Preserved `separation of concerns` (delegated implementation rather than writing large code blocks directly); enforced `worktree isolation` for concurrent writers; respected the `200k` `context budget` (consumed directory indexes, report summaries, and `git diff --stat` instead of full source/test logs); avoided redundant full-suite re-runs after Reviewer sign-off.
- **Writer**: Maintained `instruction adherence` without unrequested abstractions or scope creep; selected `regression scope` proportional to the blast radius; verified the real `runtime execution path` before emitting `DONE`.
- **Reviewer**: Operated in an isolated context; performed `contract verification` against the live `runtime execution path` (not mocks or faux environments); audited test linearity (`deterministic/linear tests`, no `if/else`, no broad `try/catch`, no weak assertions); executed defensive-code cleanup before `APPROVED_CLEANED` or issued `CHANGES_REQUESTED`.
- **integrator**: Kept single-step config/sync/push tasks lightweight (e.g., for `apply`/`push` of an already-verified commit, verified commit SHA, target file state, and clean working tree without re-running full test suites or remote `git clone`).

### 3. Preference & Convention Extraction

Mine user instructions, mid-session corrections (`user_turns > 1`), explicit approvals, and overrides from `user_excerpts` and `hc read` transcripts. Classify and route each validated convention to the appropriate memory tier:

- **Tier 1 — `hc-bot` Long-Term Memory (`memory/`, governed by `router-memory`)**:
  - **Scope**: Routing targets, machine/SSH entry points, project/service boundaries, authorization grants/prohibitions, Router-specific operational preferences (`memory.md`), and universal environment/toolchain pitfalls (`memory/environment/`).
  - **Exclusions**: Do not record repo implementation details, per-run test counts/PIDs/hashes, unverified Worker claims, or Router-invented scope/acceptance criteria.
- **Tier 2 — Role Self-Evolution Memory (`bots/<role>/MEMORY.md`, curated by `curator`)**:
  - **Scope**: Role-level operational lessons, recurring pitfalls, and verification patterns (kept concise, `<= 80` lines per role).
  - **Promotion Rule**: When a lesson recurs `>= 2` times across sessions, propose a `SOUL.md` diff for user approval rather than editing `SOUL.md` unilaterally.

### 4. Bad-Case & Failure-Mode Analysis

Use `error_tool_results`, `error_stops`, `step_error_samples`, abnormal `herdr-core` exits, and manual intervention turns to build a concrete **Defect Taxonomy**:

- **Verification & Regression Scope Drift**:
  - Single-file or config-only edits triggering full-repo or desktop regression suites.
  - Redundant re-verification of already-signed-off commits (`apply`/`push` or post-Reviewer).
  - Disproportionate test-to-implementation ratios or brittle tests coupled to private internals.
- **Defensive Bloat & Prompt Drift**:
  - Unrequested files, config surfaces, compatibility shims, or single-implementation abstractions.
  - Non-linear tests containing `if/else` branches, broad `try/catch` blocks, tautological assertions, or over-mocking that masks broken `runtime execution path` behavior.
  - `confirmation bias` (claiming success from mock runs or partial checks without end-to-end verification).
- **Toolchain & Harness Friction**:
  - Template/CLI invocation mismatches (e.g., `exit 2` from bare `agy -i` without initial prompt argument).
  - Interactive trust/permission prompts stalling headless `hc` terminals.
  - Missing `circuit breaker` triggers (agents looping >2–3 times on the same error instead of emitting `BLOCKED`).
  - `context budget` overflow (`>200k` degrading `agy` reasoning quality).

For each bad case, record: **Symptom**, **Root Cause**, **Trigger Condition**, and **Preventive Guardrail**.

### 5. Closed-Loop Remediation (Template / Harness / Prompt / Memory)

Apply user-approved improvements to the single authoritative source—never duplicate process rules across multiple layers:

- **Terminal Templates (`~/.config/herdr-core/templates/`)**: Fix startup flags, `system prompt injection`, and hard `role boundary` constraints (`template/skill feedback loop`).
- **Delegation Contract (`~/chat/hc-bot/bots/_shared/protocol.md`)**: Tighten `regression scope` rules, anti-redundant-testing clauses, `circuit breaker` thresholds, and Orchestrator `context budget` isolation.
- **Skills & `AGENTS.md`**: Add `sensor/verifier loops`, defect-prevention checklists, and updated workflow contracts; keep all `SOUL.md`, `protocol.md`, and `SKILL.md` edits concise via `~/.agents/skills/unslop/SKILL.md` and `~/.agents/skills/poteto-mode/playbooks/authoring-a-skill.md`.
- **Memory Tiers**: Update `hc-bot/memory/` (including `memory/environment/`) and `bots/<role>/MEMORY.md` per `curator` Tidy-up rules, and surface `SOUL.md` promotion diffs for user sign-off.

---

## Collector Script & Analysis Execution

Implemented with Python 3 stdlib only (read-only) under `scripts/` (`collect_sessions.py`, `pi_history.py`, `agy_history.py`; see `--help` for flags and local store schemas):

```bash
uv run --no-project python ~/chat/hc-bot/.agents/skills/router-retro/scripts/collect_sessions.py --since "2026-11-26 14:00"
uv run --no-project python ~/chat/hc-bot/.agents/skills/router-retro/scripts/pi_history.py list --since "2026-11-26 14:00" --include-subagents
uv run --no-project python ~/chat/hc-bot/.agents/skills/router-retro/scripts/agy_history.py list --since "2026-11-26 14:00"
```

### Recommended Execution Pattern

- Run deep retrospective synthesis with `agy` (e.g., `curator` template or `agy -i "<prompt>"`), passing the collector digest and targeted `hc read` outputs as input artifacts.
- Return a structured report (`DONE`) containing: (1) Role audit findings, (2) Candidate `router-memory` (`memory/` + `memory/environment/`) & `bots/<role>/MEMORY.md` entries (with evidence), (3) Bad-case defect taxonomy & preventive guardrails, and (4) Proposed `SOUL.md`/template/`protocol.md`/skill diffs for user approval.
