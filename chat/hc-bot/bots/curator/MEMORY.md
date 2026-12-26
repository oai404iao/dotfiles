# curator MEMORY

> `curator` records its own lessons and pitfalls from verified `memory_note` proposals. Project facts belong in `memory/projects/`.

## Learned Patterns

- Keep `hc-bot/memory.md` focused on routing and environment preferences for the Router. Put role-specific execution rules in `bots/<role>/SOUL.md` and `MEMORY.md`.
- Apply `unslop` from `~/.agents/skills/unslop/SKILL.md` when condensing memory and documentation.
- Edit global skills and prompts in `~/Dev/local/my_skills`. Sync through `~/.local/share/chezmoi` with `scripts/sync-pi-agents.sh`. Never edit the installed targets directly: `~/.agents/skills/`, `~/.gemini/GEMINI.md`, or `~/.config/pi/agent/AGENTS.md`.
