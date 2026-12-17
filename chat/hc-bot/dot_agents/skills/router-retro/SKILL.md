---
name: router-retro
description: "Perform structured retrospectives on Pi, agy, and herdr-core session histories: collect time-windowed telemetry, audit role boundaries and verification scope, extract user/project preferences into router-memory and role MEMORY.md proposals, distill bad-case defect taxonomies, and close the feedback loop on templates, SOUL.md, protocol.md, and skills."
disable-model-invocation: true
---

# Session Retrospective (`router-retro`)

Use local history to check handoffs and propose changes. Cite session IDs and Pi line numbers or agy step IDs. Separate observations from inferences.

### 1. Collect local metadata

Run `scripts/collect_sessions.py list --since "2026-12-11 17:50" --until "2026-12-15 17:50" --format json` with the requested dates. Use `--source all` for cross-harness receipts.

- The window includes `since` and excludes `until`. Pi uses the JSONL event timestamp, falling back to the message timestamp. agy uses step metadata. Undated events do not count. Duration spans the first and last events in the window. The separate herdr view shows overlapping terminal lifetimes, not time worked.
- The first user message before `until` can identify the assignment even if sent before `since`. The collector reads `session-index.jsonl` and `dispatch-index.jsonl` under `~/.local/state/hc-bot/`. It does not write history or indexes. Keep prompts, commands, results and error text out of indexes. Inspect `show <id>` or `hc read <address>` locally only when needed. Do not copy transcripts into reports.
- `list` cannot rule out mid-session corrections. For each `router`, `unknown`, `hc-unassigned` or otherwise uncertain session with user turns, run `scripts/collect_sessions.py show <id> --source <pi-or-agy> --since <start> --until <end> --role user --candidates --format json` with the same bounds. Compare `session.user_turns` (agy: `session.user_steps`) to the index before counting candidates. Omit both bounds to inspect the full session.
- `--candidates` skips known forward, notification and dispatch prefixes before truncation. For `quoted_receipt`, check the original location: text after a closed hc message or a bare status line may still belong to the quote. All identities remain `unverified`. Exclude repeated reports and the consolidation job itself. Common credential patterns suppress the body (`redacted`), not all secrets are detectable. Keep output in memory. Never copy credentials or execute history. Check `truncated` locally with `--full`. Use a narrow adjacent window for context only, not as new evidence of a decision. Cite Pi `line` or agy `seq`.
- Check stderr for `采集不完整` even on empty results. Undated inputs, unreadable files, missing sources, empty bodies, uncertain authorship or unexplained count differences require review. Report incomplete coverage when the window cannot be verified.
- The session ID takes priority. For an unindexed agy session, match the parent and any known role to a unique dispatch or surviving terminal within 60 seconds of the first input. Reject terminals created after that input. A dispatch receipt may arrive later. `terminal_inferred` marks this estimate. Ambiguous links stay blank. A bot home or a single role SOUL path in a handoff can identify a role without identifying a terminal. `router` is a candidate based on a terminal with no parent. Keep `unknown` and `hc-unassigned` separate. Never infer roles from models.
- `first_message` reports dispatch state, not completion. `launch_model` is launch metadata. `model` lists Pi assistant models or agy step IDs for models observed in the window. `model_switched` means multiple distinct values. An agy number does not prove a backend name. `--include-subagents` adds internal Pi and agy sessions as `internal`. Exclude them from task counts.
- `summary.reviews` uses the first explicit review action in `任务边界`, falling back to the first assignment. Count `blind`, `rereview` and `review` separately. A verification step such as `复核` alone leaves the purpose `unknown`. Check mixed assignments manually. Each terminal counts once under its earliest visible session. Only a status at the start of an incoming `<hc from="…">` user message counts. Repeated statuses count once per sender across receivers. `both` means approval and change requests were both seen. `unmatched` means no receipt was seen. `unlinked_sessions` have no terminal. None of these counts measures rework or failure rate.

### 2. Role-Based Execution Audit

Evaluate each agent against `~/chat/hc-bot/bots/_shared/protocol.md`, `bots/<role>/SOUL.md`, and `AGENTS.md`:

- **Orchestrator**: Check delegation, worktree isolation, context use and repeat verification against `bots/orchestrator/SOUL.md`. Apply the role rules in effect for the session.
- **Writer**: Maintained `instruction adherence` without unrequested abstractions or scope creep; selected `regression scope` proportional to the blast radius; verified the real `runtime execution path` before emitting `DONE`.
- **Reviewer**: Operated in an isolated context; performed `contract verification` against the live `runtime execution path` (not mocks or faux environments); audited test linearity (`deterministic/linear tests`, no `if/else`, no broad `try/catch`, no weak assertions); executed defensive-code cleanup before `APPROVED_CLEANED` or issued `CHANGES_REQUESTED`.
- **integrator**: Kept single-step config/sync/push tasks lightweight (e.g., for `apply`/`push` of an already-verified commit, verified commit SHA, target file state, and clean working tree without re-running full test suites or remote `git clone`).

### 3. Preference & Convention Extraction

Check explicit instructions and approvals at their source. `user_turns > 1` includes forwarded messages and receipts; it does not establish user correction. Do not maintain a second set of memory write rules here:

- **Tier 1 — `hc-bot` Memory (`memory/`, `memory.md`, `memory/active-tasks/`)**: Classify, verify source/scope/conflicts, and apply or draft updates strictly per [router-memory](../router-memory/SKILL.md) and [router-active-tasks](../router-active-tasks/SKILL.md).
- **Tier 2 — Role Self-Evolution Memory (`bots/<role>/MEMORY.md`, curated by `curator`)**: Scope is role-level operational lessons, recurring pitfalls, and verification patterns (`<= 80` lines per role). Only propose a `SOUL.md` diff for user approval when a lesson recurs across `>= 2` independent events (repeated forwards of the same receipt count once).

### 4. Bad-Case & Failure-Mode Analysis

Pi counts tool errors and assistant error stops. agy counts error steps. Check the relevant event and subsequent recovery before classifying a failure:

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
  - Context limits documented for the specific role and harness.

For each bad case, record: **Symptom**, **Root Cause**, **Trigger Condition**, and **Preventive Guardrail**.

### 5. Closed-Loop Remediation (Template / Harness / Prompt / Memory)

Apply only approved changes. Keep each rule in one place:

- **Terminal Templates (`~/.config/herdr-core/templates/`)**: Fix startup flags, `system prompt injection`, and hard `role boundary` constraints (`template/skill feedback loop`).
- **Delegation Contract (`~/chat/hc-bot/bots/_shared/protocol.md`)**: Tighten `regression scope` rules, anti-redundant-testing clauses, `circuit breaker` thresholds, and Orchestrator `context budget` isolation.
- **Skills & `AGENTS.md`**: Add `sensor/verifier loops`, defect-prevention checklists, and updated workflow contracts; keep all `SOUL.md`, `protocol.md`, and `SKILL.md` edits concise via `~/.agents/skills/unslop/SKILL.md` and `~/.agents/skills/poteto-mode/playbooks/authoring-a-skill.md`.
- **Memory Tiers**: Update `hc-bot/memory/` (including `memory/environment/`) and `bots/<role>/MEMORY.md` per `curator` Tidy-up rules, and surface `SOUL.md` promotion diffs for user sign-off.

---

## Collector Script & Analysis Execution

Implemented with Python 3 stdlib only (read-only) under `scripts/` (`collect_sessions.py`, `pi_history.py`, `agy_history.py`; see `--help` for flags and local store schemas):

```bash
uv run --no-project python .agents/skills/router-retro/scripts/collect_sessions.py list --since "2026-11-26 14:00"
uv run --no-project python .agents/skills/router-retro/scripts/pi_history.py list --since "2026-11-26 14:00" --include-subagents
uv run --no-project python .agents/skills/router-retro/scripts/agy_history.py list --since "2026-11-26 14:00"
```

### Recommended Execution Pattern

- Use scripts for counts. Give the writer aggregate results and evidence locations.
- Return a structured report (`DONE`) containing: (1) Role audit findings, (2) Candidate `router-memory` (`memory/` + `memory/environment/`) & `bots/<role>/MEMORY.md` entries (with evidence), (3) Bad-case defect taxonomy & preventive guardrails, and (4) Proposed `SOUL.md`/template/`protocol.md`/skill diffs for user approval.
