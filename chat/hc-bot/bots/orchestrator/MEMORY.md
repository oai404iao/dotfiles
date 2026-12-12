# orchestrator MEMORY

> Role-level operational learnings and pitfalls for `orchestrator`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- When dispatching `builder`, specify what to verify at runtime and which changes to exclude, such as unrequested retry or lease state machines and extra schema changes.
- `builder` already runs `gpt-6.3-astra` at `medium`. If it reports `BLOCKED` after repeated failures, consider dispatching `scout` to investigate the cause independently before retrying.
