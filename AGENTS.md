# Repository instructions

This is the chezmoi source for a personal Arch Linux environment, not an application or a backup of `$HOME`. Work from the source root, normally `~/.local/share/chezmoi`. Treat the repository as public.

These rules take precedence over global instructions where both apply.

## Find the owning source

Read only the task-relevant guide before changing a subsystem. Do not duplicate subsystem contracts here; the owning guides and `tests/check-*.sh` hold them.

| Change | Read before working |
|---|---|
| Source naming, ownership, generated vs mutable state | [How it works](docs/how-it-works.md) |
| Machine flags, deployment conditions, new capabilities | [Configuration](docs/configuration.md) |
| Shell environment, Node paths, or Zsh dependencies | [Shell](docs/shell.md), then [Zsh](docs/zsh.md) for external changes |
| Desktop apps, locale, keyring, or output profiles | [Desktop](docs/desktop.md) and its linked task guide |
| Niri custom or DMS switching, DMS integration | [Desktop shells](docs/desktop-shells.md) |
| DMS plugins, overlay, or launcher | [DMS plugin ownership](docs/dms-plugins.md) |
| Tether policy or live setup | [Tether](docs/tether.md) |
| Pi providers, extensions, modifiers, or agents | [Pi](docs/pi.md) and its linked guides |
| Shared skills selection and installer | [Skills](docs/skills.md) |
| Git identity inventory or encrypted routing | [Git](docs/git.md) |
| SSH identities, hosts, or inbound ownership | [SSH](docs/ssh.md) |
| Publishing or rewriting history | [Publication](docs/publication.md) |

Use the [documentation index](docs/index.md) for guides not listed above.

## Preserve ownership

- Edit declarative sources, not installed targets, caches, histories, sessions, databases, generated runtime state, or downloaded packages.
- Classify every new target before adding it per [who owns a file](docs/how-it-works.md#decide-who-owns-a-file). Add targets one at a time; never recursively `chezmoi add` `$HOME`, `.config`, or an XDG root.
- Git owns reproducible settings, templates, pins, recipients, and secret references. Bitwarden owns credentials and SSH private keys. age owns static encrypted metadata. Applications own mutable state.
- `README.md`, `README.zh-CN.md`, `AGENTS.md`, `docs/`, `scripts/`, and `tests/` are source-only and must stay in `.chezmoiignore`.
- Preserve lockfiles unless explicitly updating dependencies (never incidentally regenerate `dot_config/nvim/lazy-lock.json`).
- Use a focused development branch and Conventional Commits. Preserve dirty worktrees; never run destructive Git cleanup (`git clean -fdx`, `reset --hard`, forced checkout).
- Keep both READMEs semantically synchronized. Write docs and source comments in concise English.

## Protect credentials and destination state

Read [Security](docs/security.md) before secret-related previews or takeover.

- `--skip-secrets` does not redact existing destination credentials or exclude native encrypted sources. Broad status, diff, or apply commands must also pass `--exclude=encrypted`, and secret-bearing destination diffs remain unsafe.
- Never diff Pi `auth.json` or an existing Pi `models.json` that might contain literal keys. Never `chezmoi add` `auth.json` or commit rendered credentials. Use [Pi authentication](docs/pi-authentication.md) for sanitization.
- Never print `rbw get` output or decrypted SSH or Git inventory. Validate real ciphertext only with the no-output trusted checks.
- Accessing the real vault, calling a paid model API, sending Telegram, or running live authentication requires an explicit user request. Offline tests must never do these things. Preserve `rbw`'s lock state.
- Inspect and apply explicit reviewed target paths only. Back up existing destinations before forcing ownership. Never run an unreviewed full-HOME `chezmoi apply` or `chezmoi update`.
- On initialized machines, never rerun `chezmoi init` to silence a warning; use `chezmoi edit-config` or back up and review intentionally.
- Ignored files are not disposable. Capability changes relinquish ownership rather than deleting targets or stopping enabled services.
- Agent scratch work uses retained task directories under `~/.local/state/agents/tmp/` per [scratch-path procedure](docs/security.md#use-task-local-scratch-paths), with no credentials. Repository scripts may use `/usr/bin/rm -rf` only on a verified disposable `mktemp` path.

## Verify the change

Run `./tests/check-source.sh` and `git diff --check` from the source root, then follow [Develop and verify](docs/development.md#run-the-complete-checks). Pi tests must use `tests/fixtures/pi/bin/rbw`, never the real vault. Use `CHECK_PRIVATE_CONFIG=1 ./tests/check-git.sh` and `CHECK_PRIVATE_CONFIG=1 ./tests/check-ssh.sh` for changed ciphertext; publication requires `CHECK_PRIVATE_CONFIG=1 ./tests/check-source.sh` and [Publication](docs/publication.md).

Report completed work, checks actually run, skips, and blockers. Never claim live behavior from static rendering.

## Code and comment style

- Match nearby format. POSIX scripts use `#!/bin/sh` and `set -eu`; Bash tests use strict mode. Quote path expansions and use `--` before filesystem operands. Keep KDL modules numerically ordered.
- JSON must parse strictly without duplicate keys, and rendered template output must remain valid.
- Prefer surgical edits. Keep comments short, precise, and limited to non-obvious intent, invariants, ordering, error modes, or domain rules.
