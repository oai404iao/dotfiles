# Pi authentication

The repository stores provider endpoints and secret-manager command references,
not resolved API keys. Use this page when adopting an existing Pi installation,
changing credentials, or diagnosing a failed lookup. For models and defaults,
see [Pi configuration](pi.md#defaults-and-model-reference).

## Credential ownership

| Item | Owner and behavior |
| --- | --- |
| `models.json` | Declarative metadata; deliberately omits `apiKey`. |
| `auth.json` | Private machine-local credentials, with managed command references merged in. |
| Managed provider keys | A locally encrypted token, or a Bitwarden entry for an unenrolled slot. |
| Pi Notify `config.json` | Channel template; headless mode resolves Telegram credentials into a private file. |
| Shell startup | Exports paths, never provider credentials. |

The executable [`modify_private_auth.json`](../dot_config/private_pi/agent/modify_private_auth.json)
merges entries with `"type": "api_key"`. With the helper installed, it writes
these `key` references:

| Provider | Command reference |
| --- | --- |
| `deepseek`, `openai`, `xai` | `!"$HOME/.local/bin/pi-machine-key" get spiredive` |
| `typesafe` | `!"$HOME/.local/bin/pi-machine-key" get commandcode` |

For an unenrolled slot, the helper runs `rbw unlocked && rbw get 'pi spiredive api key'`
or `rbw unlocked && rbw get 'pi commandcode api key'`. If neither the helper nor
its state directory exists, an auth-only apply writes these `rbw` commands
directly. Install the helper first and reapply auth to switch. If local state
exists but the helper is unavailable, the modifier refuses to switch to `rbw`.

Apply installs references without contacting `rbw`. It replaces only `type`
and `key` for these providers, preserving extra API-key fields such as `env`
and every unrelated provider, including OAuth credentials. The target is mode
`0600`. Never `chezmoi add auth.json`, commit rendered authentication data,
or substitute retrieved key values.

Anthropic and Google credentials are unmanaged. Existing entries, including
older Zerocat command references, are preserved on apply. Before explicitly
using either provider on the new route, remove or replace any old credential
via Pi so it is not sent to the new endpoint. Command Code's Jev classifier
needs a Command Code key, not a direct TypeSafe or Spiredive key.

## Restore Pi without unlocking the vault

Sync the [helper](../dot_local/bin/executable_pi-machine-key) and the modifier
through Git. Never sync the tokens, ciphertexts, or local identity. The helper
uses Arch's `/usr/bin/python3`, `/usr/bin/age`, and `/usr/bin/age-keygen`.
It needs no desktop session, TPM, boot hook, or unlocked keyring.

1. On each of the three online machines, install **only the helper** from the
   reviewed source. Back up an existing helper first. These commands leave
   Pi's current auth references in place.

   ```sh
   mkdir -p -- "$HOME/.local/bin"
   chezmoi apply --exclude=scripts,encrypted,externals "$HOME/.local/bin/pi-machine-key"
   ```

2. Enroll `spiredive` for the default model and `commandcode` for unattended
   Jev. To reuse the existing tokens, run these commands on each machine
   with its local `rbw` already unlocked:

   ```sh
   ~/.local/bin/pi-machine-key import-rbw spiredive
   ~/.local/bin/pi-machine-key import-rbw commandcode
   ~/.local/bin/pi-machine-key status
   ```

   `import-rbw` reads the same entries as `get`, encrypts each token locally,
   and verifies decryption. It refuses an existing slot, even if damaged.
   It never prompts, writes to the vault, edits `auth.json`, or restarts Pi.

   For independent revocation, issue separate tokens for this machine instead.
   Enter each at the hidden prompt in a private terminal. Never put a token
   in a command, environment variable, file, or chat.

   ```sh
   ~/.local/bin/pi-machine-key enroll spiredive
   ~/.local/bin/pi-machine-key enroll commandcode
   ~/.local/bin/pi-machine-key status
   ```

3. Check for `local` on each required slot. This confirms decryption, not
   which references Pi uses. `rbw` means the slot is not enrolled. `error`
   means a local check failed and the helper will not fall back to the vault.
   `status` prints no keys and contacts neither the provider nor `rbw`.
   Do not use `get` for diagnostics. It writes a secret to Pi's pipe.
4. If Pi already uses the helper, skip this step. Otherwise, at the next
   planned restart, [exit Pi, back up auth, and apply only the auth
   target](#apply-authentication-references-safely). Restart Pi and its children.
5. When the laptop comes online, [pull and review the source](usage.md#update-the-source).
   Repeat steps 1 through 4 with fresh laptop tokens. Do not copy another
   machine's state or run a full apply.

### Rotate, revoke, or recover

The first enrollment creates a Pi-only age identity at
`~/.local/state/pi/machine-keys/identity.txt`, separate from chezmoi's identity.
Each slot has its own `<slot>/token.age` under that directory. Directories use
mode `0700` and files use `0600`. The identity has no passphrase. A process
running as you, or anyone with both the identity and ciphertext, can read the
tokens. A locked vault does not protect them.

- To rotate a token, issue a new one and run `enroll` for that slot.
  The helper verifies decryption before replacing the ciphertext atomically.
  Changes in Bitwarden do not update local copies. Check `status` and restart
  Pi on each machine using the old token before revoking it at the provider.
  Local verification cannot tell whether the provider accepts a token.
- To retire a machine or respond to loss, revoke its tokens at both providers.
  Revoking a shared token affects every machine using it. Deleting files or
  logging out of Pi does not revoke tokens.
- A missing or corrupt ciphertext inside a slot directory fails closed. Fix
  permissions or enroll a replacement for that slot. If the identity is lost,
  revoke both tokens, move the entire `machine-keys` directory aside privately,
  and enroll again. Do not substitute the chezmoi identity.
- To return one slot to `rbw`, exit Pi, revoke any machine-only token, and move
  that slot directory out of `machine-keys` to private storage. Confirm `rbw`
  with `status` and unlock the vault before restarting Pi. Removing both slot
  directories returns both to `rbw`. No auth rewrite is needed.

## Apply authentication references safely

**Never display or capture an `auth.json` diff**, even with `--skip-secrets`.
The modifier preserves unrelated secrets, so its output is not safe to preview.
The same prohibition applies to the rendered Telegram target. Do not diff or
apply the whole Pi directory.

1. Exit every active Pi process using this agent directory. Otherwise Pi and
   chezmoi can write authentication state concurrently.
2. Privately back up the existing target outside the chezmoi source **and outside
   `~/.local/state/agents/tmp/`**. Use directory mode `0700` and file mode
   `0600`; do not print or log the contents. Retained agent scratch is not a
   credential backup location.
3. Review the modifier source and run `./tests/check-pi.sh`. Its synthetic
   credentials test merge/rejection behavior without the real vault.
4. Apply only the authentication target:

   ```sh
   chezmoi apply --exclude=scripts,encrypted ~/.config/pi/agent/auth.json
   ```

5. Restart Pi. Only slots that use `rbw` need an unlocked vault at first use.

Applying this target itself does **not** require an unlocked vault.

### Resolve a rejected input

An existing managed-provider entry with a type other than `api_key` is a
conflict. The modifier fails without emitting replacement JSON or overwriting
the target; it never silently converts OAuth. If you explicitly choose to
replace that login, remove it yourself, for example with the provider selected
in Pi's `/logout`, then exit Pi before applying again.

Malformed, duplicate-key, non-object, or non-finite JSON is also rejected
without echoing credential-bearing input. Repair deliberately from the private
backup; do not discard unrelated credentials to make the modifier succeed.

## Understand first-use caching

Stored `auth.json` credentials take precedence over `models.json`. Pi resolves
an auth-file `!command` when first needed and caches successful **and failed**
results for the process lifetime. The identical Spiredive command serves all
three of its providers after one successful resolution; Command Code resolves
independently.

Restart Pi and independently launched subagents after rotation or a failed
lookup. A running process retains its cached result even after `rbw lock` or
an [agent timeout](ssh.md#agent-lifecycle).

For slots using `rbw`, the `rbw unlocked` gate fails without prompting when
locked. A lock between that check and `rbw get` can still cause a prompt.
Unlock interactively before the first lookup:

```sh
rbw unlock
```

This is a live vault operation. Do not print `rbw get` output or use Pi's
credential-printing commands as a diagnostic. The upstream
[provider reference](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md#load-an-api-key-from-a-command)
describes command caching; commands in `models.json` have a different,
request-time contract and are not used here.

## Adopt a legacy model file containing a key

An unmanaged or pre-takeover `models.json` may contain literal credentials.
`--skip-secrets` does not redact existing destination content: **do not diff it**.

1. Make the same private, restricted backup described above, outside source
   and retained agent scratch.
2. Migrate the key to Bitwarden and verify that copy before replacement.
3. Review the sanitized model source, then replace the explicit target:

   ```sh
   chezmoi apply --force --exclude=scripts,encrypted ~/.config/pi/agent/models.json
   ```

4. Use the separate authentication workflow for command references. After the
   migration is accepted, move the old credential-bearing backup to Trash.

Do not force ownership before the backup and verified Bitwarden copy exist.

## Render headless Telegram credentials

Only `graphical = false` selects Telegram. Pi Notify does not support command
or environment interpolation, so chezmoi retrieves these entries when rendering
`~/.config/pi/agent/extensions/pi-notify/config.json`:

- `pi telegram bot token`
- `pi telegram chat id`

For an authorized headless setup, privately back up that existing target,
unlock `rbw`, and apply only the explicit file without displaying a diff:

```sh
chezmoi apply --exclude=scripts,encrypted \
  ~/.config/pi/agent/extensions/pi-notify/config.json
```

The rendered file uses `channel = "telegram"` and a nested `telegram` object
containing `enabled`, `botToken`, `chatId`, and `requestTimeoutMs`. It contains
plaintext credentials and must remain mode `0600`. Graphical profiles manage
the same target with only `channel = "local"`, without retrieving credentials.
The retired `extensions/pi-telegram-notify/config.json` stays unmanaged and is
not deleted or read by Pi Notify. Back it up privately before deliberately
migrating existing values; rendering still uses the same Bitwarden entries.
See [notification switching](pi-packages.md#notifications-by-machine-profile)
for the accompanying settings change and delivery limits.

## What the checks establish

`tests/check-pi.sh` tests command-reference merging, private permissions, idempotence,
invalid-input rejection, conflict preservation, and isolated apply without
vault access. It imports synthetic tokens from a fake vault, checks that imports
cannot overwrite slots, and tests manual enrollment through a pseudo-terminal.
It uses real age encryption and an isolated home for rotation and failure tests.
Vault and Telegram checks use `tests/fixtures/pi/bin/rbw`. Testing real keys,
sending notifications, and making paid model requests require explicit
authorization and are outside this suite.
