# builder MEMORY

> Role-level operational learnings and pitfalls for `builder`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- Keep tests linear and contract-focused; avoid testing mocks or private internals.
- Stop at 2–3 failed retries on the same error and emit `BLOCKED` instead of adding speculative workarounds.
