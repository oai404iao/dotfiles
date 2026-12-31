# Configure the shell environment

Bash and Zsh share a POSIX environment. Both configurations deploy regardless
of the `shell` preference. Chezmoi does not change the account's login shell.

## Startup and ownership

| Startup | Managed files in order |
|---|---|
| Zsh command or script, including ordinary SSH commands | `~/.zshenv` loads `shell/env.sh` |
| Non-login Bash that reads `~/.bashrc` | `~/.bashrc` loads `shell/env.sh` |
| Login Bash or Zsh | `~/.bash_profile` or `$ZDOTDIR/.zprofile` loads `shell/profile.sh` after `/etc/profile`. The profile loads `shell/env.sh` once. |
| Interactive Bash or Zsh | After the above, `~/.bashrc` or `$ZDOTDIR/.zshrc` loads `shell/interactive.sh` and the shell's ordered `rc.d` modules |
| Ordinary `bash -c`, Bash scripts and `sh` | Inherit the parent environment. No global `BASH_ENV` or `ENV`. |

Paths under `shell/` are relative to `$XDG_CONFIG_HOME`, normally `~/.config`.
`~/.zshenv` sets `ZDOTDIR` to `$XDG_CONFIG_HOME/zsh` even on login. The XDG
`.zshenv` delegates to the home entrypoint when `ZDOTDIR` was inherited.

- `env.sh` loads `toolchains.sh` for XDG roots, tool settings and PATH. It
  defaults `LANG` to `en_US.UTF-8` when neither `LANG` nor `LC_ALL` is set,
  leaving category overrides intact. It supplies editor and pager defaults
  without replacing explicit choices. With `sshAgent=true` it also loads
  `ssh-agent.sh` without replacing a forwarded socket or unlocking an agent.
  Keep this layer silent and free of credentials, prompts and terminal setup.
- `profile.sh` adds session settings, including graphical askpass and
  `PASEO_HOME`. On graphical machines, a local login before
  the display starts sets Chinese for `niri-session`. SSH and commands inside
  a running desktop retain their incoming locale.
- `interactive.sh` clears locale overrides, sets all categories to English
  and refreshes `GPG_TTY`. See [desktop locale](desktop-session.md#locale-split)
  for `gui` and user services. Zsh loads the Powerlevel10k preferences from
  `$XDG_CONFIG_HOME/p10k/p10k.zsh` and defaults the `z` database to
  `$XDG_STATE_HOME/zsh/z`. `ZSHZ_DATA` or `_Z_DATA` can select an existing
  database. Startup does not move `~/.z`.

### Upgrade the shared environment

Before following a component's targeted migration, back up and review the
following files. Apply the shared files before switching startup files:

1. Under `~/.config/shell/`, deploy `toolchains.sh`, `env.sh`, `profile.sh`
   and `interactive.sh`. Include `ssh-agent.sh` when `sshAgent=true`.
2. Update `~/.zshenv`, `~/.config/zsh/.zprofile`, `~/.bash_profile` and
   `~/.bashrc`. An old `~/.zshenv` bypasses `env.sh` for remote commands.

After this upgrade, reapply `env.sh` when changing `sshAgent` and `profile.sh`
when changing `graphical`. Both are rendered from `.tmpl` sources.

## Toolchain paths

`toolchains.sh` preserves explicit non-empty overrides and supplies XDG
defaults. It configures paths, not installations or automatic data migration.

The first standard system bin directory marks where user tools go. Project
directories ahead of it keep priority. Switching tool roots replaces the
corresponding default directories inherited from a parent shell.
`~/.local/bin` supplies the Pi launcher;
`$PI_CODING_AGENT_DIR/bin` comes last so bundled tools such as `fd` only fill
gaps. The same ordering applies when Arch has appended pnpm after `/usr/bin`.
Arch's login scripts can replace `PNPM_HOME` and `EDITOR` before the managed
profile runs. The profile selects `nvim` over the system `vim` default.

| Tool | Default location / behavior |
|---|---|
| pnpm | `PNPM_HOME=$XDG_DATA_HOME/pnpm`; its root and `bin/` join PATH |
| npm / Node | npm cache under `$XDG_CACHE_HOME/npm`, config under `$XDG_CONFIG_HOME/npm/npmrc`, REPL history under `$XDG_STATE_HOME` |
| Rust | Cargo and rustup under `$XDG_DATA_HOME` |
| Go | GOPATH under `$XDG_DATA_HOME/go`, module cache below it, build cache under `$XDG_CACHE_HOME/go-build` |
| Java / Gradle | System default JVM if available; preferences under `$XDG_CONFIG_HOME/java`, Gradle under `$XDG_DATA_HOME/gradle` |
| Maven 3 | Regenerable repository under `$XDG_CACHE_HOME/maven/repository`; XDG settings selected only if present |
| Docker | `$XDG_CONFIG_HOME/docker` |
| .NET / NuGet | CLI data under `$XDG_DATA_HOME/dotnet`; bundle/package/HTTP/plugin caches under `$XDG_CACHE_HOME` |

`env.sh` defaults `DSH_HOME` to `$XDG_DATA_HOME/dsh` and
`AGY_CLI_AUTO_COMPACT_OVERRIDE` to `200K`, including in non-login terminals
and SSH commands that read the shared environment. Both respect explicit
values. DSH keeps its configuration, credentials, and runtime
data together there; the whole root stays unmanaged. Existing `~/.dsh` data
is not moved automatically. Set an override in the launch environment, not in
DSH's `.env` file.

The shared login environment exports `PASEO_HOME`, defaulting to
`$XDG_DATA_HOME/paseo`, so the CLI uses the same home as the managed service
on the standard XDG layout. The service explicitly uses
`~/.local/share/paseo`; custom shell overrides do not relocate it. See
[Paseo migration](paseo.md#migrate-an-existing-home) before moving existing data.

## User-level Node.js

Install pnpm 12 separately from Arch's official `extra/pnpm` package. After
deploying the shared toolchain file, install the user runtime and npm without
`sudo`:

```sh
. "${XDG_CONFIG_HOME:-$HOME/.config}/shell/toolchains.sh"
pnpm runtime set node 24 -g
pnpm add -g npm@12.1.0
```

These are explicit network/package operations, not source checks. pnpm itself
remains system-package-managed. Node.js and npm/npx live under `PNPM_HOME`;
downloaded runtimes and global packages are not chezmoi source.

`dot_config/pnpm/modify_private_config.yaml` merges the `@getpaseo/*` and
`@earendil-works/pi-*` release-age exceptions into `~/.config/pnpm/config.yaml`.
It preserves existing exceptions,
pnpm-managed `globalShims`, and other settings without changing the release-age
limit for other packages. For an existing machine, back up that config, review
its targeted diff, and apply only `~/.config/pnpm/config.yaml`; no package update
or service restart is performed.

Open a new terminal and check:

```sh
command -v node npm npx pnpm
```

Node/npm/npx should resolve under `$PNPM_HOME/bin`; pnpm should resolve to
the selected system package. Pi's separate hoisted npm layout is described in
[Pi packages](pi-packages.md), not a repository-wide package-manager policy.

## Migrate existing shell files

1. Keep the current terminal open.
2. Back up `~/.bash_profile`, `~/.bashrc`, `~/.zshenv`, `~/.config/bash`, and
   `~/.config/zsh`. Move an obsolete `~/.zshrc` into the backup; Zsh now
   reads `~/.config/zsh/.zshrc`.
3. For nvm migration, also back up `shell/toolchains.sh`, `shell/nvm.sh`,
   `bash/rc.d/50-node.bash`, and `zsh/rc.d/50-node.zsh` under `~/.config`.
4. Run `./tests/check-shell.sh`, review explicit sanitized targets, and apply
   only those targets. `.chezmoiremove` retires the old nvm loaders; review
   those removals too.
5. Prepare the user Node runtime if needed, then check a new login and
   interactive shell before closing the original terminal.

New shells discard inherited nvm runtime PATH entries and `NVM_*` variables.
Chezmoi does not uninstall nvm or its global packages. Migrate required tools
first, then separately remove the old system package and move its user runtime
directory to the trash when no longer needed. Do not restore startup loaders
to work around a missing replacement tool.

For Oh My Zsh and nested plugins, use the separate
[Zsh migration guide](zsh.md); do not recursively import downloaded trees.

## Herdr terminal configuration

Install and update Herdr separately through the AUR `herdr-bin` package; do not
use `herdr update` for this package-managed installation. Chezmoi owns only
`~/.config/herdr/config.toml`, not sessions, sockets, logs, plugins, saved
machines, or worktrees. Settings changed in Herdr's UI must be reflected in
the source before the next apply.

The configuration uses Catppuccin Mocha (`theme.name = "catppuccin"`) and a
`Ctrl+a` prefix: `|`/`-` split, `h/j/k/l` focus panes, `r` reloads configuration,
and `Shift+r` enters resize mode. Directory-following splits and mouse
copy-on-select use Herdr's built-in defaults. Other preferences stay at their
defaults, and existing tmux configuration remains independent.

Before taking over an existing config, review and back it up. Validate and
apply only this target:

```sh
HERDR_CONFIG_PATH="$PWD/dot_config/herdr/config.toml" herdr config check
mkdir -p -- ~/.config/herdr
chezmoi diff --skip-secrets --exclude=encrypted ~/.config/herdr/config.toml
chezmoi apply --exclude=scripts,encrypted ~/.config/herdr/config.toml
herdr config check
```

New clients read the file on launch. In an existing client, choose **reload
config** from Herdr's global menu when ready; this also refreshes local
keybindings. Applying the file does not restart or reload a running session.

## Herdr app keyboard configuration

`hc` is the separate, headless herdr-core CLI; the graphical client is
`herdr-app`, not `hc-app`. Install it separately. Chezmoi owns only
`~/.config/herdr-app/keys.json`; settings, layouts, mods, generated guides,
and runtime data remain application-owned. The old Herdr config is independent.

The managed keymap omits the `Alt+Up` binding and adds these sequences to the
Linux defaults:

| Sequence | Action |
|---|---|
| `Ctrl+a`, then `\|` | Split right (vertical divider) |
| `Ctrl+a`, then `-` | Split down (horizontal divider) |
| `Ctrl+a`, then `h/j/k/l` | Focus left/down/up/right |
| `Ctrl+a`, then `Ctrl+a` | Send a literal `Ctrl+a` to the terminal |

`Ctrl+a` now starts a sequence instead of immediately moving the shell cursor
to the start of the line. The old `r` reload and `Shift+r` resize-mode bindings
have no equivalent app commands and are not bound. The app watches keymap
changes automatically. These bindings use the
[upstream key format and commands](https://github.com/herdrdev/herdr-app/blob/f896da489de594fdb18a92a31dd953da3cf58da2/defaults/AGENTS.md#keys-keysjson).
`hc attach` has no pane layout or matching prefix actions, so this configuration
does not change `~/.config/herdr-core/config.toml` or its detach key.

Before applying, back up and review an existing keymap: this is a complete
keymap, not an overlay on application defaults. Run `./tests/check-shell.sh`,
then review and apply only the target when the app is installed:

```sh
mkdir -p -- ~/.config/herdr-app
chezmoi diff --skip-secrets --exclude=encrypted ~/.config/herdr-app/keys.json
chezmoi apply --exclude=scripts,encrypted ~/.config/herdr-app/keys.json
```

Check the shortcuts in the app and inspect `~/.config/herdr-app/keys.error`
if loading fails. Offline source checks cover JSON and isolated deployment,
not GUI input handling.

## Verify changes

```sh
./tests/check-shell.sh
./tests/check-rbw.sh
git diff --check
```

The shell check covers syntax, locale/toolchain environment, startup behavior,
and pinned external fixtures without contacting upstream. The rbw check uses
fixtures for config merging and terminal selection, not the real vault.
Run the [complete source suite](development.md) before finishing a source change.
