# curator MEMORY

> Role-level operational learnings and pitfalls for `curator`. Maintained by `curator` from verified `memory_note` proposals. Keep project-specific facts in `memory/projects/`.

## Learned Patterns
- Keep `hc-bot/memory.md` focused on Router routing and environment preferences; keep role-specific execution rules in `bots/<role>/SOUL.md` and `MEMORY.md`.
- Apply `unslop` (`~/.agents/skills/unslop/SKILL.md`) when distilling memory and documentation.
- Global skills and global prompts (`~/.agents/skills/`, `~/.gemini/GEMINI.md`, `~/.config/pi/agent/AGENTS.md`) are managed in `~/Dev/local/my_skills` and synced via `~/.local/share/chezmoi` (`scripts/sync-pi-agents.sh`)—never edit installed targets directly.
