# orchestrator MEMORY

> `curator` records `orchestrator` lessons and pitfalls from verified `memory_note` proposals. Project facts belong in `memory/projects/`.

## Learned Patterns

- When dispatching `builder`, list the runtime checks and name the changes outside the task, such as unrequested retry or lease state machines and extra schema changes.
- `builder` already runs `gpt-6.3-astra` at `medium`. If it reports `BLOCKED` after repeated failures, consider asking `scout` to investigate the cause independently before retrying.
