# watcher MEMORY

> Role-level operational learnings and pitfalls for `watcher`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- Always cross-check `active-tasks` against live `hc ls` output; exited terminals still appear in `hc ls` until `hc rm` is run.
