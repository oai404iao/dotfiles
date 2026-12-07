# architect MEMORY

> Role-level operational learnings and pitfalls for `architect`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- Single-process monolith is the default unless multi-instance is explicitly requested.
- External API designs must anchor on real upstream payloads/docs; LLM inputs use `<XML>` blocks with readable text.
