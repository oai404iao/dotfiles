# reviewer MEMORY

> Role-level operational learnings and pitfalls for `reviewer`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- When reviewing GPT (`sol`/`astra`) output, check specifically for unrequested retry/lease state machines, broad `try/catch` error swallowing, and `if/else` branching inside tests.
- For LLM semantic extraction, validate output structure and types rather than literal substring presence.
