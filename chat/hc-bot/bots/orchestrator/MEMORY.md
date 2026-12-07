# orchestrator MEMORY

> Role-level operational learnings and pitfalls for `orchestrator`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- When dispatching `pi` (`gpt-6.2-sol` / `astra`) Writers, state explicit runtime verification points and a concrete "Do NOT" exclusion list (no unrequested retry/lease state machines, no extra schema changes).
- When `builder` (`sol`) hits `BLOCKED` after 2–3 retries on the same error, evaluate switching to `astra` (`xhigh`) or dispatching `scout` for isolated root-cause discovery rather than looping.
