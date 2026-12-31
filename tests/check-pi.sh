#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
source_dir="$repo_dir/dot_config/private_pi/agent"

python3 - "$source_dir" <<'PY'
import json
import os
import pathlib
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import termios

source_dir = pathlib.Path(sys.argv[1])
repo_dir = source_dir.parents[2]

expected = {
    "modify_private_auth.json",
    "modify_private_settings.json.tmpl",
    "npm/modify_private_pnpm-workspace.yaml",
    "private_models.json",
    "private_keybindings.json",
    "private_subagent.json.tmpl",
    "themes/private_chezmoi-dark.json",
    "exact_agents/private_scout.md",
    "exact_agents/private_reviewer.md",
    "exact_agents/private_worker.md",
    "exact_agents/private_comment-sicko.md",
    "exact_agents/private_poteto-agent.md",
    "extensions/hc-session-index.ts",
    "extensions/pi-codex/private_config.json.tmpl",
    "extensions/pi-codex/private_models.json.tmpl",
    "extensions/pi-notify/private_config.json.tmpl",
    "extensions/private_gpt-6-prompt.ts",
    "extensions/private_jev.ts",
}
actual = {
    str(path.relative_to(source_dir))
    for path in source_dir.rglob("*")
    if path.is_file()
}
if actual != expected:
    raise SystemExit(
        f"unexpected Pi source inventory: missing={sorted(expected - actual)}, "
        f"extra={sorted(actual - expected)}"
    )

expected_ignored = {
    ".config/pi/agent/trust.json",
    ".config/pi/agent/models-store.json",
    ".config/pi/agent/external-thinking.json",
    ".config/pi/agent/npm/*",
    "!.config/pi/agent/npm/pnpm-workspace.yaml",
    ".config/pi/agent/git/",
    ".config/pi/agent/bin/",
    ".local/share/pi/extensions/",
    ".config/pi/agent/extensions/pi-telegram-notify/",
    ".config/pi/agent/pi-codex-minimal-tools/",
    ".config/pi/agent/.pi-subagent/",
    ".config/pi/agent/pi-rsi/",
    ".config/pi/agent/sessions/",
    ".local/state/pi/agent/sessions/",
    ".local/state/pi/machine-keys/",
    ".local/state/agents/tmp/",
    ".config/pi/agent/recovery-fragments/",
    ".config/pi/agent/extensions/pi-permission-system/",
    ".config/pi/agent/workflows/model-tiers.json",
    ".config/pi/agent/workflows/projects/",
}
ignore_lines = set((repo_dir / ".chezmoiignore").read_text().splitlines())
if not expected_ignored <= ignore_lines:
    raise SystemExit(
        f"missing Pi ignore rules: {sorted(expected_ignored - ignore_lines)}"
    )
if ".config/pi/agent/npm/" in ignore_lines:
    raise SystemExit("Pi pnpm build policy is hidden by a directory-wide ignore")
if ".config/pi/agent/auth.json" in ignore_lines:
    raise SystemExit("Pi auth command-reference modifier is hidden by an ignore")

externals = (repo_dir / ".chezmoiexternal.toml").read_text()
if ".config/pi/" in externals:
    raise SystemExit("Pi global instructions are synced by scripts/sync-pi-agents.sh, not externals")
if ".agents/prompts/gpt-6.2.md" in externals:
    raise SystemExit("Pi GPT-6 prompt must be synced by scripts/sync-gpt-6.2-prompt.sh")

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(text):
    return json.loads(text, object_pairs_hook=unique_object)


for path in source_dir.rglob("*.json"):
    if not path.name.startswith("modify_"):
        load_json(path.read_text())

theme_source = source_dir / "themes/private_chezmoi-dark.json"
for path, name in (
    (source_dir / "private_models.json", "models"),
    (source_dir / "private_keybindings.json", "keybindings"),
    (theme_source, "theme"),
):
    if load_json(path.read_text()).get("$schema") != f"https://pi.dev/schemas/{name}.schema.json":
        raise SystemExit(f"Pi {name} must reference the official schema")

auth_modifier = source_dir / "modify_private_auth.json"
scratch_root = pathlib.Path.home() / ".local/state/agents/tmp"
scratch_root.mkdir(parents=True, exist_ok=True)
scratch = pathlib.Path(tempfile.mkdtemp(prefix="check-pi.", dir=scratch_root))
home = scratch / 'home with "quotes"'
home.mkdir()
helper = home / ".local/bin/pi-machine-key"
keys = home / ".local/state/pi/machine-keys"
auth_commands = {
    "deepseek": "!rbw unlocked && rbw get 'pi spiredive api key'",
    "openai": "!rbw unlocked && rbw get 'pi spiredive api key'",
    "xai": "!rbw unlocked && rbw get 'pi spiredive api key'",
    "typesafe": "!rbw unlocked && rbw get 'pi commandcode api key'",
}
auth_defaults = {
    provider: {"type": "api_key", "key": command}
    for provider, command in auth_commands.items()
}
existing_auth = {
    "openai": {"type": "api_key", "key": "synthetic-old-key", "env": {"EXTRA": "keep"}},
    "anthropic": {"type": "api_key", "key": "!old-command", "futureField": True},
    "google": {"type": "oauth", "access": "synthetic-google-access"},
    "typesafe": {"type": "api_key", "key": "!old-jev-command", "futureField": "keep"},
    "openai-codex": {
        "type": "oauth", "access": "synthetic-access",
        "refresh": "synthetic-refresh", "expires": 123456789,
    },
    "unrelated": {"type": "api_key", "key": "synthetic-unrelated-key"},
    "futureProvider": {"type": "future", "nested": [True, {"keep": "原样"}]},
}


def modify_auth(old):
    return subprocess.run(
        [str(auth_modifier)], input=old, text=True, capture_output=True,
        env={**os.environ, "HOME": str(home)},
    )


for original in ({}, existing_auth):
    expected_auth = {**original, **auth_defaults}
    for provider in auth_commands.keys() & original.keys():
        expected_auth[provider] = {**original[provider], **auth_defaults[provider]}
    inputs = (json.dumps(original),) if original else ("", " \n", "{}")
    for old in inputs:
        result = modify_auth(old)
        if result.returncode or load_json(result.stdout) != expected_auth:
            raise SystemExit("Pi auth modifier changed command references or lost local credentials")
        repeated = modify_auth(result.stdout)
        if repeated.returncode or repeated.stdout != result.stdout:
            raise SystemExit("Pi auth modifier is not idempotent")

invalid_auth = [
    "null", "[]", "true", '"synthetic-secret"', "{synthetic-secret",
    '{"duplicate": 1, "duplicate": 2}',
    '{"unrelated": {"nested": 1, "nested": 2}}',
    '{"unrelated": NaN}', '{"unrelated": Infinity}',
    '{"unrelated": 1e400}', '{"unrelated": -1e400}',
]
for provider in auth_commands:
    for conflict in (None, [], True, "synthetic-secret", {}, {"type": "future"},
                     {"type": "oauth", "access": "synthetic-secret"}):
        invalid_auth.append(json.dumps({provider: conflict}))
for invalid in invalid_auth:
    rejected = modify_auth(invalid)
    if rejected.returncode == 0 or rejected.stdout or "synthetic-secret" in rejected.stderr:
        raise SystemExit("Pi auth modifier accepted unsafe input or exposed credentials")
print("Pi auth command-reference merge and rejection checks passed")

settings_modifier = source_dir / "modify_private_settings.json.tmpl"
notification_package = "npm:@oai404iao/pi-notify@0.2.0"
common_packages = {
    "npm:@juicesharp/rpiv-ask-user-question@2.16.0",
    "npm:@oai404iao/pi-codex-core@4.0.2",
    "npm:@oai404iao/pi-codex-tools@0.4.3",
    "npm:@oai404iao/pi-subagent@1.6.1",
    "npm:@oai404iao/pi-rsi@0.1.0",
    "npm:pi-open-artifacts@0.42.0",
    "npm:pi-tidy@0.15.1",
}
expected_defaults = {
    "$schema": "https://pi.dev/schemas/settings.schema.json",
    "defaultProvider": "openai",
    "defaultModel": "gpt-6.3-astra",
    "defaultThinkingLevel": "medium",
    "modelThinkingLevels": {"openai/gpt-6.3-astra": "high"},
    "steeringMode": "all",
    "defaultTools": ["+codemode"],
    "codemode": {"mode": "on"},
    "hideThinkingBlock": True,
    "enabledModels": [
        "openai/gpt-5.6-sol",
        "openai/gpt-6-astra",
        "openai/gpt-6-luna",
        "openai/gpt-6.1-sol",
        "openai/gpt-6.1-terra",
        "deepseek/deepseek-flash",
        "openai/gpt-6.2-sol",
        "openai/gpt-6.2-astra",
        "openai/gpt-6.3-astra",
        "anthropic/claude-haiku-5-5",
    ],
    "npmCommand": ["pnpm", "--config.node-linker=hoisted"],
    "theme": "dark",
    "tidy": {"userMessageFill": True, "replyMetrics": True, "frameMessages": False},
    "sessionDir": "~/.local/state/pi/agent/sessions",
}


def modify_settings(script, old):
    result = subprocess.run(
        [sys.executable, "-c", script], input=old,
        text=True, capture_output=True, check=True,
    )
    return load_json(result.stdout)


def check_settings(script, notification_package, home):
    existing = {
        "$schema": "https://example.invalid/old-settings.schema.json",
        "lastChangelogVersion": "preserve-me",
        "futureState": {"preserve": [True, "unknown"]},
        "defaultTools": ["read"],
        "modelThinkingLevels": {"openai/gpt-6.3-astra": "low", "openai/gpt-6-luna": "low"},
        "codemode": {"mode": "only", "inlineBudget": 1234, "futureOption": True},
        "tidy": {"userMessageFill": False, "replyMetrics": False, "frameMessages": True, "collapseTurns": False},
        "npmCommand": ["npm"],
        "packages": [str(home / "Dev/local/omp/pi-extensions/pi-tree-continue")],
    }
    for old in ("", json.dumps(existing)):
        settings = modify_settings(script, old)
        packages = settings.pop("packages")
        package_sources = {
            package if isinstance(package, str) else package["source"]
            for package in packages
        }
        expected_packages = common_packages | {notification_package}
        if package_sources != expected_packages or len(packages) != len(expected_packages):
            raise SystemExit("unexpected Pi package inventory or notification overlap")
        expected = dict(expected_defaults)
        if old:
            expected.update({
                "lastChangelogVersion": existing["lastChangelogVersion"],
                "futureState": existing["futureState"],
                "modelThinkingLevels": {**existing["modelThinkingLevels"], **expected_defaults["modelThinkingLevels"]},
                "codemode": {**existing["codemode"], "mode": "on"},
                "tidy": {**existing["tidy"], **expected_defaults["tidy"]},
            })
        if settings != expected:
            raise SystemExit("Pi settings defaults or preserved mutable state changed")
        settings["packages"] = packages
        if modify_settings(script, json.dumps(settings)) != settings:
            raise SystemExit("Pi settings modifier is not idempotent")
    return settings

for name in ("scout", "reviewer", "worker", "comment-sicko", "poteto-agent"):
    text = (source_dir / f"exact_agents/private_{name}.md").read_text()
    parts = text.split("---", 2)
    if len(parts) != 3 or parts[0].strip() or not parts[2].strip():
        raise SystemExit(f"Pi {name} definition must be frontmatter followed by a non-empty body")
    frontmatter = {
        key.strip(): value.strip()
        for line in parts[1].splitlines()
        if ":" in line
        for key, value in [line.split(":", 1)]
    }
    if frontmatter.get("name") != name or not frontmatter.get("description"):
        raise SystemExit(f"Pi {name} definition is missing its name or description")
    if "thinking" in frontmatter and frontmatter["thinking"] not in (
        "off", "minimal", "low", "medium", "high", "xhigh", "max"
    ):
        raise SystemExit(f"Pi {name} uses an unsupported thinking level")
    if "tools" in frontmatter:
        tools = [tool.strip() for tool in frontmatter["tools"].split(",")]
        if not all(tools) or any("*" in tool or tool[0] in "+-" for tool in tools):
            raise SystemExit(f"Pi {name} tools must be exact comma-separated names")
    if name == "scout":
        if frontmatter.get("model") != "openai/gpt-6-luna":
            raise SystemExit("Pi scout does not use GPT-6 Luna")
        if frontmatter.get("thinking") != "high":
            raise SystemExit("Pi scout thinking level is not high")
    if name == "worker":
        if {"tools", "model", "thinking"} & frontmatter.keys():
            raise SystemExit("Pi worker must use inherited tool policy, model, and thinking")
    elif name == "poteto-agent":
        if {"tools", "model"} & frontmatter.keys():
            raise SystemExit("Pi poteto-agent must use inherited tool policy and model")
        if frontmatter.get("thinking") != "high":
            raise SystemExit("Pi poteto-agent thinking level is not high")
    else:
        expected_tools = "read, grep, find, ls, bash, codemode, web_search" if name == "scout" \
            else "read, grep, find, ls, bash, codemode"
        if frontmatter.get("tools") != expected_tools:
            raise SystemExit(f"Pi {name} ordinary-tool ceiling changed unexpectedly")

models = json.loads((source_dir / "private_models.json").read_text())
providers = models.get("providers", {})
expected_providers = {"anthropic", "deepseek", "google", "openai", "typesafe", "xai"}
if set(providers) != expected_providers:
    raise SystemExit("unexpected Pi provider inventory")
if any("apiKey" in provider for provider in providers.values()):
    raise SystemExit("Pi provider credentials must stay in local auth.json")
if any(
    key.lower() == "user-agent"
    for provider in providers.values()
    for key in provider.get("headers", {})
):
    raise SystemExit("Pi providers must not override User-Agent")
if providers["anthropic"] != {
    "baseUrl": "https://api.commandcode.ai/provider",
    "modelOverrides": {
        "claude-sonnet-5-5": {"contextWindow": 300000},
        "claude-opus-5-5": {"contextWindow": 300000},
        "claude-haiku-5-5": {
            "contextWindow": 160000,
            "compat": {
                "supportsMidConvoSystemMessages": False,
                "supportsMidConvoToolAdditions": False,
                "supportsMidConvoEffort": False,
            },
        },
    },
}:
    raise SystemExit("unexpected Anthropic route or model overrides")
if providers["google"] != {"baseUrl": "https://www.zzshu.cc/v1beta"}:
    raise SystemExit("Google must use its native API and catalog at the configured endpoint")
if providers["typesafe"] != {"baseUrl": "https://api.commandcode.ai/provider/v1"}:
    raise SystemExit("Jev must use Command Code's System One base URL without a duplicate suffix")
openai = providers["openai"]
deepseek = providers["deepseek"]
expected_context_overrides = {
    "gpt-5.6-luna": 350000,
    "gpt-5.6-sol": 350000,
    "gpt-5.6-terra": 350000,
    "gpt-6-astra": 350000,
    "gpt-6-luna": 350000,
    "gpt-6-sol": 350000,
    "gpt-6.1-sol": 350000,
    "gpt-6.2-sol": 350000,
    "gpt-6.2-astra": 350000,
    "gpt-6.3-astra": 350000,
}
if openai.get("modelOverrides") != {
    model_id: {"contextWindow": size} for model_id, size in expected_context_overrides.items()
}:
    raise SystemExit("unexpected OpenAI context overrides")
if deepseek.get("modelOverrides") != {"deepseek-flash": {"contextWindow": 350000}}:
    raise SystemExit("DeepSeek Flash context window is not 350K")
custom_openai_models = {
    model["id"]: model
    for model in openai.get("models", [])
}
if set(custom_openai_models) != {"gpt-5.6-sol-cyber"}:
    raise SystemExit("unexpected custom OpenAI model inventory")
if custom_openai_models["gpt-5.6-sol-cyber"].get("contextWindow") != 350000:
    raise SystemExit("GPT-5.6 Sol Cyber context window is not 350K")
if "models" in deepseek:
    raise SystemExit("DeepSeek provider must use Pi's built-in model catalog")

if shutil.which("chezmoi"):
    execute_template = [
        "chezmoi",
        "--config",
        "/dev/null",
        "--config-format",
        "toml",
        "execute-template",
        "--file",
    ]
    build_modifier = source_dir / "npm/modify_private_pnpm-workspace.yaml"
    approved_builds = {
        "@google/genai@2.21.0": True,
        "esbuild@0.28.2": True,
        "protobufjs@7.6.6": True,
    }

    def modify_build_policy(old):
        return subprocess.run(
            [str(build_modifier)], input=old, text=True, capture_output=True
        )

    def parse_yaml(text):
        result = subprocess.run(
            [*execute_template[:-1], "--with-stdin",
             "{{ .chezmoi.stdin | fromYaml | toJson }}"],
            input=text, text=True, capture_output=True, check=True,
        )
        return load_json(result.stdout)

    fresh_policy = modify_build_policy("")
    if fresh_policy.returncode or parse_yaml(fresh_policy.stdout) != {"allowBuilds": approved_builds}:
        raise SystemExit("Pi pnpm fresh policy must approve only three exact versions")
    existing_policy = """allowBuilds:
  '@google/genai': true
  'esbuild@>=0.1.0': true
  protobufjs: '?'
  esbuild: false
  unrelated: false
  other@1.0.0: true
futureSetting:
  preserve: [one, two]
strictDepBuilds: true
"""
    modified = modify_build_policy(existing_policy)
    if modified.returncode or parse_yaml(modified.stdout) != {
        "allowBuilds": {**approved_builds, "unrelated": False, "other@1.0.0": True},
        "futureSetting": {"preserve": ["one", "two"]},
        "strictDepBuilds": True,
    }:
        raise SystemExit("Pi pnpm policy must narrow owned selectors and preserve other settings")
    for valid in (fresh_policy.stdout, modified.stdout):
        repeated = modify_build_policy(valid)
        if repeated.returncode or repeated.stdout != valid:
            raise SystemExit("Pi pnpm build policy modifier is not idempotent")
    for invalid in (
        "null", "[]", "true", "scalar", "allowBuilds: null",
        "allowBuilds: []", "allowBuilds: true", "allowBuilds: scalar",
        "allowBuilds: [", "allowBuilds: {}\nallowBuilds: {}",
        "allowBuilds:\n  esbuild: true\n  esbuild: false",
        "---\nallowBuilds: {}", "allowBuilds: {}\n---\nother: true",
        "allowBuilds: {}\n...\nother: true",
    ):
        rejected = modify_build_policy(invalid)
        if rejected.returncode == 0 or rejected.stdout.strip():
            raise SystemExit("Pi pnpm policy modifier accepted invalid or ambiguous YAML")

    fixture_source = scratch / "source"
    shutil.copytree(
        repo_dir, fixture_source,
        ignore=shutil.ignore_patterns(".git", ".worktrees", ".chezmoiexternal.toml"),
    )
    fake_bin = scratch / "bin"
    fake_bin.mkdir()
    rbw_log = scratch / "rbw-calls"
    fake_rbw = fake_bin / "rbw"
    fake_rbw.write_text(
        '#!/bin/sh\nset -eu\n'
        'printf "%s\\n" "$*" >> "$PI_TEST_RBW_LOG"\n'
        'exec "$PI_TEST_RBW_FIXTURE" "$@"\n'
    )
    fake_rbw.chmod(0o700)
    fixture_env = {
        **os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"), "PNPM_HOME": str(home / ".local/share/pnpm"),
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "PI_TEST_RBW_LOG": str(rbw_log),
        "PI_TEST_RBW_FIXTURE": str(repo_dir / "tests/fixtures/pi/bin/rbw"),
    }

    # Fake curl copies a local payload so the sync script runs offline.
    sync_bin = scratch / "sync-bin"
    sync_bin.mkdir()
    (sync_bin / "curl").write_text(
        '#!/bin/sh\nset -eu\n'
        'while [ "$1" != --output ]; do shift; done\n'
        'cp -- "$PI_TEST_AGENTS_PAYLOAD" "$2"\n'
        'exit "${PI_TEST_CURL_STATUS:-0}"\n'
    )
    (sync_bin / "curl").chmod(0o700)
    sync_payload = scratch / "global-instructions.md"
    sync_target = home / ".config/pi/agent/AGENTS.md"
    gemini_target = home / ".gemini/GEMINI.md"
    sync_env = {
        **fixture_env, "PI_TEST_AGENTS_PAYLOAD": str(sync_payload),
        "PI_CODING_AGENT_DIR": str(sync_target.parent),
        "PATH": f"{sync_bin}{os.pathsep}{fixture_env['PATH']}",
    }

    def run_sync(*args):
        return subprocess.run(
            ["sh", str(repo_dir / "scripts/sync-pi-agents.sh"), *args],
            text=True, capture_output=True, check=True, env=sync_env,
        ).stdout

    sync_payload.write_text("Synthetic reviewed instructions.\n")
    dry_diff = run_sync("--dry-run")
    if "+Synthetic reviewed" not in dry_diff or sync_target.exists() or gemini_target.exists():
        raise SystemExit("Pi instructions dry-run must show the diff without writing")
    run_sync()
    run_sync()
    for target, expected_name in ((sync_target, "AGENTS.md"), (gemini_target, "GEMINI.md")):
        if target.read_text() != sync_payload.read_text():
            raise SystemExit(f"Global instructions sync did not install {target}")
        if target.stat().st_mode & 0o777 != 0o600:
            raise SystemExit(f"Global instructions {target} must remain mode 0600")
        if sorted(p.name for p in target.parent.iterdir()) != [expected_name]:
            raise SystemExit(f"Global instructions sync left temporary files beside {target}")
    sync_payload.write_text("")
    if (
        subprocess.run(
            ["sh", str(repo_dir / "scripts/sync-pi-agents.sh")],
            capture_output=True, env=sync_env,
        ).returncode == 0
        or sync_target.read_text() != "Synthetic reviewed instructions.\n"
        or gemini_target.read_text() != "Synthetic reviewed instructions.\n"
    ):
        raise SystemExit("Pi instructions sync must reject an empty download")
    sync_target.unlink()
    gemini_target.unlink()
    if rbw_log.exists():
        raise SystemExit("Pi instructions sync unexpectedly accessed rbw")
    print("Pi global instructions offline sync checks passed")

    chezmoi = [
        "chezmoi", "--config", "/dev/null", "--config-format", "toml",
        "--source", str(fixture_source), "--destination", str(home),
        "--persistent-state", str(scratch / "chezmoi-state.boltdb"),
    ]
    agent_dir = home / ".config/pi/agent"
    auth_target = agent_dir / "auth.json"
    settings_target = agent_dir / "settings.json"
    telegram_target = agent_dir / "extensions/pi-telegram-notify/config.json"
    telegram_target.parent.mkdir(parents=True)
    telegram_target.write_text('{"preserveDesktopConfig": true}\n')
    telegram_target.chmod(0o600)
    notify_target = agent_dir / "extensions/pi-notify/config.json"
    profile_settings = {}
    for graphical, niri in ((False, False), (True, True), (True, False)):
        profile = (graphical, niri)
        command = [
            *chezmoi, "--override-data",
            json.dumps({"graphical": graphical, "niri": niri}),
        ]
        rendered = subprocess.run(
            [*command, "execute-template", "--file", str(settings_modifier)],
            text=True, capture_output=True, check=True, env=fixture_env,
        ).stdout
        profile_settings[profile] = check_settings(
            rendered, notification_package, home
        )
        inventory = subprocess.run(
            [*command, "managed", "--include=files", "--exclude=encrypted,externals", str(agent_dir)],
            text=True, capture_output=True, check=True, env=fixture_env,
        ).stdout.splitlines()
        if ".config/pi/agent/extensions/pi-telegram-notify/config.json" in inventory:
            raise SystemExit("Retired Telegram configuration must remain unmanaged")
        if not {".config/pi/agent/extensions/pi-notify/config.json",
                ".config/pi/agent/settings.json"} <= set(inventory):
            raise SystemExit("Pi profile managed settings/notification inventory is incorrect")
        if ".config/pi/agent/auth.json" not in inventory:
            raise SystemExit("Pi auth command references must be managed in every profile")
        if ".config/pi/agent/extensions/jev.ts" not in inventory:
            raise SystemExit("Pi Jev classifier extension must be managed in every profile")
        if ".config/pi/agent/extensions/gpt-6-prompt.ts" not in inventory:
            raise SystemExit("Pi GPT-6 prompt extension must be managed in every profile")

        rbw_log.write_text("")
        fresh_auth = None if profile == (False, False) else "{}"
        for old in (fresh_auth, json.dumps(existing_auth)):
            if old is not None:
                auth_target.write_text(old)
                auth_target.chmod(0o644)
            apply_auth = [
                *command, "apply", "--force", "--exclude=scripts,encrypted,externals",
                str(auth_target),
            ]
            subprocess.run(
                apply_auth, text=True, capture_output=True, check=True, env=fixture_env,
            )
            expected_auth = load_json(modify_auth(old or "").stdout)
            if load_json(auth_target.read_text()) != expected_auth:
                raise SystemExit("Pi auth apply lost local credentials or command references")
            if auth_target.stat().st_mode & 0o777 != 0o600:
                raise SystemExit("Pi auth target must remain mode 0600")
            applied = auth_target.read_bytes()
            subprocess.run(
                apply_auth, text=True, capture_output=True, check=True, env=fixture_env,
            )
            if auth_target.read_bytes() != applied:
                raise SystemExit("Pi auth apply is not idempotent")
        if rbw_log.read_text():
            raise SystemExit("Pi auth apply unexpectedly accessed rbw")
    legacy_auth = auth_target.read_bytes()
    for invalid in invalid_auth:
        auth_target.write_text(invalid)
        rejected = subprocess.run(
            apply_auth, text=True, capture_output=True, env=fixture_env,
        )
        if rejected.returncode == 0 or auth_target.read_text() != invalid:
            raise SystemExit("Pi auth apply overwrote invalid or conflicting credentials")
        if "synthetic-secret" in rejected.stdout + rejected.stderr:
            raise SystemExit("Pi auth apply exposed rejected credentials")
    auth_target.write_bytes(legacy_auth)
    if rbw_log.read_text():
        raise SystemExit("Pi auth rejection unexpectedly accessed rbw")
    print("Pi auth isolated apply, private permissions, and conflict preservation checks passed")

    def check_vault(command, slot):
        def lookup(unlocked):
            result = subprocess.run(
                ["/bin/sh", "-c", command[1:]], capture_output=True,
                env={**fixture_env, "PI_TEST_RBW_UNLOCKED": unlocked},
            )
            calls = rbw_log.read_text().splitlines()
            rbw_log.write_text("")
            return result, calls

        locked, calls = lookup("0")
        assert locked.returncode and not locked.stdout and calls == ["unlocked"]
        unlocked, calls = lookup("1")
        assert not unlocked.returncode and unlocked.stdout == b"synthetic-api-key\n"
        assert calls == ["unlocked", f"get pi {slot} api key"]

    expected_auth = load_json(legacy_auth)
    check_vault(expected_auth["openai"]["key"], "spiredive")
    check_vault(expected_auth["typesafe"]["key"], "commandcode")
    print("Pi credential unlock gate checks passed (mocked locked/unlocked vault)")

    helper.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [*command, "apply", "--exclude=scripts,encrypted,externals", str(helper)],
        check=True, env=fixture_env,
    )
    assert auth_target.read_bytes() == legacy_auth
    subprocess.run(apply_auth, check=True, env=fixture_env)
    managed = load_json(auth_target.read_text())
    spiredive = '!"$HOME/.local/bin/pi-machine-key" get spiredive'
    commandcode = '!"$HOME/.local/bin/pi-machine-key" get commandcode'
    for provider in ("deepseek", "openai", "xai"):
        expected_auth[provider]["key"] = spiredive
    expected_auth["typesafe"]["key"] = commandcode
    assert managed == expected_auth and not keys.exists() and not rbw_log.read_text()
    check_vault(managed["openai"]["key"], "spiredive")

    def enroll(slot, value, success=True):
        master, slave = pty.openpty()
        with os.fdopen(master, "wb", buffering=0) as terminal, os.fdopen(slave, "rb") as tty:
            with subprocess.Popen(
                [helper, "enroll", slot], env=fixture_env, start_new_session=True,
                stdin=tty, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as process:
                try:
                    ready, _, _ = select.select([process.stderr], [], [], 5)
                    assert ready and not termios.tcgetattr(tty)[3] & termios.ECHO
                    terminal.write(value + b"\n")
                    output, errors = process.communicate(timeout=5)
                finally:
                    process.kill()
                assert (process.returncode == 0) == success and not output
                assert not value or value not in errors

    def resolve(provider, env, check=True):
        return subprocess.run(
            ["/bin/sh", "-c", managed[provider]["key"][1:]],
            capture_output=True, env=env, timeout=5, check=check,
        )

    no_vault = {"HOME": str(home), "PATH": str(scratch / "empty-path")}
    initial = subprocess.run([helper, "status"], capture_output=True, check=True, env=no_vault)
    assert initial.stdout == b"spiredive: rbw\ncommandcode: rbw\n" and not keys.exists()

    def import_rbw(slot, *, unlocked="1", get="", success=False):
        result = subprocess.run(
            [helper, "import-rbw", slot], capture_output=True, timeout=5,
            env={**fixture_env, "PI_TEST_RBW_UNLOCKED": unlocked, "PI_TEST_RBW_GET": get,
                 "PI_TEST_RBW_SLOT": str(keys / slot)},
        )
        assert (result.returncode == 0) == success and not result.stdout
        assert b"synthetic-api-key" not in result.stderr
        calls = rbw_log.read_text().splitlines()
        rbw_log.write_text("")
        return calls

    assert import_rbw("spiredive", unlocked="0") == ["unlocked"]
    assert import_rbw("spiredive", get="fail") == ["unlocked", "get pi spiredive api key"]
    assert import_rbw("spiredive", get="empty") == ["unlocked", "get pi spiredive api key"]
    assert not keys.exists()
    assert import_rbw("spiredive", success=True) == ["unlocked", "get pi spiredive api key"]
    assert resolve("openai", no_vault).stdout == b"synthetic-api-key"
    first = (keys / "spiredive/token.age").read_bytes()
    assert b"synthetic-api-key" not in first
    assert not import_rbw("spiredive")
    assert (keys / "spiredive/token.age").read_bytes() == first
    enroll("spiredive", b"synthetic-first")
    assert resolve("openai", no_vault).stdout == b"synthetic-first"
    check_vault(managed["typesafe"]["key"], "commandcode")
    assert import_rbw("commandcode", get="occupy") == ["unlocked", "get pi commandcode api key"]
    assert not import_rbw("commandcode")
    (keys / "commandcode").rmdir()
    assert import_rbw("commandcode", success=True) == ["unlocked", "get pi commandcode api key"]
    assert resolve("typesafe", no_vault).stdout == b"synthetic-api-key"
    print("Pi rbw import checks passed (locked, failed, create-only, concurrent slot, offline read)")
    enroll("commandcode", b"synthetic-second")
    enroll("spiredive", b"synthetic-rotated")
    enroll("spiredive", b"", success=False)
    assert resolve("xai", no_vault).stdout == b"synthetic-rotated"
    assert resolve("typesafe", no_vault).stdout == b"synthetic-second"
    status = subprocess.run([helper, "status"], capture_output=True, check=True, env=no_vault)
    assert status.stdout == b"spiredive: local\ncommandcode: local\n" and not status.stderr
    for directory in (keys, keys / "spiredive", keys / "commandcode"):
        assert directory.stat().st_mode & 0o777 == 0o700
    for file in (keys / "identity.txt", keys / "spiredive/token.age", keys / "commandcode/token.age"):
        assert file.stat().st_mode & 0o777 == 0o600 and b"synthetic-" not in file.read_bytes()
    helper.rename(helper.with_suffix(".missing"))
    rejected = subprocess.run(apply_auth, capture_output=True, env=fixture_env)
    assert rejected.returncode and load_json(auth_target.read_text()) == managed
    helper.with_suffix(".missing").rename(helper)
    damaged = keys / "spiredive/token.age"
    damaged.write_bytes(damaged.read_bytes()[:-1])
    broken = resolve("deepseek", {**fixture_env, "PI_TEST_RBW_UNLOCKED": "1"}, check=False)
    assert broken.returncode and not broken.stdout and not rbw_log.read_text()
    status = subprocess.run([helper, "status"], capture_output=True, env=no_vault)
    assert status.returncode and status.stdout == b"spiredive: error\ncommandcode: local\n"
    assert resolve("typesafe", no_vault).stdout == b"synthetic-second"
    print("Pi machine key checks passed (hidden TTY, age, rotation, no rbw, damaged slot)")

    # Apply only isolated fixtures; desktop rendering must not ask even the fake vault.
    settings_target.write_text(json.dumps(profile_settings[(False, False)]))
    for graphical, niri in ((True, True), (False, False), (True, False), (False, False)):
        old_telegram = telegram_target.read_bytes()
        rbw_log.write_text("")
        command = [
            *chezmoi, "--override-data",
            json.dumps({"graphical": graphical, "niri": niri}),
        ]
        subprocess.run(
            [*command, "apply", "--force", "--exclude=scripts,encrypted,externals",
             str(settings_target), str(agent_dir / "extensions")],
            text=True, capture_output=True, check=True, env=fixture_env,
        )
        if load_json(settings_target.read_text()) != profile_settings[(graphical, niri)]:
            raise SystemExit("Pi applied settings do not match the selected profile")
        if settings_target.stat().st_mode & 0o777 != 0o600:
            raise SystemExit("Pi settings target must remain mode 0600")
        if telegram_target.read_bytes() != old_telegram:
            raise SystemExit("Pi apply changed the retired Telegram configuration")
        notification = load_json(notify_target.read_text())
        if graphical:
            if rbw_log.read_text() or notification != {"channel": "local"}:
                raise SystemExit("Desktop Pi apply accessed rbw or enabled a network notification channel")
        else:
            if not rbw_log.read_text():
                raise SystemExit("Headless Pi apply did not render Telegram credentials")
            if notification != {
                "channel": "telegram",
                "telegram": {"enabled": True, "botToken": "123456:test-token",
                             "chatId": "-123456789", "requestTimeoutMs": 10000},
            }:
                raise SystemExit("Notification template did not preserve the headless Telegram contract")
        if notify_target.stat().st_mode & 0o777 != 0o600:
            raise SystemExit("Pi notification target must remain mode 0600")
    print("Pi notification profiles and isolated apply checks passed")

    theme_target = agent_dir / "themes/chezmoi-dark.json"
    subprocess.run(
        [*command, "apply", "--exclude=scripts,encrypted,externals", str(theme_target.parent)],
        text=True, capture_output=True, check=True, env=fixture_env,
    )
    theme = load_json(theme_target.read_text())
    if theme != load_json(theme_source.read_text()) or theme.get("name") != theme_target.stem:
        raise SystemExit("Pi theme must be deployed under its declared name")
    if theme_target.stat().st_mode & 0o777 != 0o600:
        raise SystemExit("Pi theme target must have mode 0600")

    policy_dir = home / ".config/pi/agent/npm"
    policy_dir.mkdir(parents=True)
    (policy_dir / "pnpm-workspace.yaml").write_text(fresh_policy.stdout)
    pnpm = shutil.which("pnpm")
    if pnpm:
        version = subprocess.run(
            [pnpm, "--version"], text=True, capture_output=True, check=True,
            env=fixture_env,
        ).stdout.strip()
        if version.startswith("12."):
            consumed = subprocess.run(
                [pnpm, "--dir", str(policy_dir), "config", "get", "--json", "allowBuilds"],
                text=True, capture_output=True, check=True, env=fixture_env,
            )
            if load_json(consumed.stdout) != approved_builds:
                raise SystemExit("pnpm 12 did not consume the Pi build policy")
        else:
            print(f"pnpm 12 policy consumption skipped: found {version}")
    else:
        print("pnpm 12 policy consumption skipped: pnpm unavailable")
    inventory = subprocess.run(
        ["chezmoi", "--config", "/dev/null", "--config-format", "toml",
         "--source", str(fixture_source), "--destination", str(home),
         "--persistent-state", str(scratch / "chezmoi-state.boltdb"),
         "--override-data", '{"graphical":false,"niri":false}',
         "managed", "--include=files", "--exclude=encrypted,externals", str(policy_dir)],
        text=True, capture_output=True, check=True, env=fixture_env,
    )
    if inventory.stdout.splitlines() != [".config/pi/agent/npm/pnpm-workspace.yaml"]:
        raise SystemExit("Only the Pi npm build policy may be managed")
    print(f"Pi pnpm policy checks passed (retained fixtures: {scratch})")

    prompt_target = home / ".agents/prompts/gpt-6.2.md"
    # Apply the complete isolated source so this also catches a reintroduced seed.
    apply_fixture = [
        *command, "apply", "--force", "--skip-secrets", "--exclude=scripts,encrypted,externals",
    ]
    subprocess.run(apply_fixture, check=True, env=fixture_env)
    if prompt_target.exists():
        raise SystemExit("Chezmoi apply must leave a missing Pi GPT-6 prompt absent")
    prompt_target.parent.mkdir(parents=True, exist_ok=True)
    old_prompt = b"# Previously installed prompt\n"
    prompt_target.write_bytes(old_prompt)
    prompt_target.chmod(0o640)
    subprocess.run(apply_fixture, check=True, env=fixture_env)
    if prompt_target.read_bytes() != old_prompt or prompt_target.stat().st_mode & 0o777 != 0o640:
        raise SystemExit("Chezmoi apply changed the existing Pi GPT-6 prompt or its mode")

    sync_prompt = ["sh", str(repo_dir / "scripts/sync-gpt-6.2-prompt.sh")]
    updated_prompt = b"# Synthetic updated prompt\n\nKeep trailing spaces.  \n"
    sync_payload.write_bytes(updated_prompt)
    subprocess.run(sync_prompt, check=True, env=sync_env)
    if prompt_target.read_bytes() != updated_prompt or prompt_target.stat().st_mode & 0o777 != 0o600:
        raise SystemExit("Pi GPT-6 prompt sync must install the downloaded bytes in mode 0600")
    for payload, status in ((b"partial download", "18"), (b"", "0")):
        sync_payload.write_bytes(payload)
        failed = subprocess.run(sync_prompt, capture_output=True,
                                env={**sync_env, "PI_TEST_CURL_STATUS": status})
        if failed.returncode == 0 or prompt_target.read_bytes() != updated_prompt:
            raise SystemExit("Pi GPT-6 prompt sync replaced the target after a failed download")
    if sorted(p.name for p in prompt_target.parent.iterdir()) != [prompt_target.name]:
        raise SystemExit("Pi GPT-6 prompt sync left temporary files")
    print("Pi GPT-6 prompt unmanaged ownership and offline sync checks passed")

    node, pi = shutil.which("node"), shutil.which("pi")
    if node and pi:
        subprocess.run(
            [node, "--experimental-import-meta-resolve", str(repo_dir / "tests/check-pi-gpt-6-prompt.mjs"),
             pi, str(scratch)], check=True, env={**fixture_env, "PI_CODING_AGENT_DIR": str(agent_dir)},
        )
    else:
        print("Pi GPT-6 prompt runtime checks skipped: node or pi unavailable")

    templates = (
        "private_subagent.json.tmpl",
        "extensions/pi-codex/private_config.json.tmpl",
        "extensions/pi-codex/private_models.json.tmpl",
    )
    for relative in templates:
        result = subprocess.run(
            [*execute_template, str(source_dir / relative)],
            text=True,
            capture_output=True,
            check=True,
        )
        rendered = load_json(result.stdout)
        package = (
            "pi-subagent@1.6.1"
            if relative == "private_subagent.json.tmpl"
            else "pi-codex-runtime@4.1.0"
        )
        schema = "models" if relative.endswith("private_models.json.tmpl") else "config"
        schema_url = f"https://unpkg.com/@oai404iao/{package}/{schema}.schema.json"
        if rendered.get("$schema") != schema_url:
            raise SystemExit(f"schema version does not match the pinned package: {relative}")
        if relative == "private_subagent.json.tmpl":
            expected_subagent = {
                "$schema": schema_url,
                "agentScope": "user",
                "maxDepth": 3,
                "maxConcurrentAgents": 8,
                "inheritExtensions": True,
                "maxOutputBytes": 51200,
                "openAIIdentity": True,
            }
            if rendered != expected_subagent:
                raise SystemExit("Pi subagent asynchronous multi-agent configuration changed unexpectedly")
        elif relative == "extensions/pi-codex/private_config.json.tmpl":
            deprecated_keys = {
                "directImageApiFallback",
                "nativeProviderTools",
                "openaiTransport",
                "openaiWebSocketPrewarm",
                "compactionMode",
                "requestProfile",
                "apiKeyMode",
                "webSearchEnabled",
                "viewImage",
                "viewImageWorkspaceOnly",
                "applyPatchEnabled",
                "additionalModelIds",
                "fastMode",
            }
            if deprecated_keys & rendered.keys():
                raise SystemExit("Codex tools config retains deprecated settings")
            for key in ("codexRequestExtensions", "applyPatch"):
                if rendered.get(key) is not True:
                    raise SystemExit(f"Codex tools global switch changed unexpectedly: {key}")
            if rendered.get("webSearch") != {"mode": "live"}:
                raise SystemExit("Codex tools must use live web search")
            if rendered.get("endpoint_config") != []:
                raise SystemExit("Codex tools must not invent endpoint capability declarations")
            if rendered.get("webSocketEnabled") is not True:
                raise SystemExit("Codex tools WebSocket transport is disabled")
            if rendered["service_tier"] is not None:
                raise SystemExit("Codex tools sets a service tier by default")
            if rendered.get("imageGeneration") is not False:
                raise SystemExit("Codex tools image generation is enabled")
        elif relative == "extensions/pi-codex/private_models.json.tmpl":
            profiles = {
                profile["id"]: profile
                for profile in rendered["models"]
            }
            if any("viewImage" in profile.get("tools", {}) for profile in profiles.values()):
                raise SystemExit("Codex profiles retain the removed viewImage setting")
            if set(profiles) != {
                "openai/gpt-5.6-sol",
                "openai/gpt-6-astra",
                "openai/gpt-6-luna",
                "openai/gpt-6-sol",
                "openai/gpt-6.1-terra",
                "openai/gpt-6.2-sol",
                "openai/gpt-6.2-astra",
                "openai/gpt-6.3-astra",
            }:
                raise SystemExit("unexpected Codex tool profile inventory")
            for model_id in ("openai/gpt-6.1-terra", "openai/gpt-6.2-sol", "openai/gpt-6.2-astra", "openai/gpt-6.3-astra"):
                if profiles[model_id] != {"id": model_id, "extends": "openai/gpt-6-astra"}:
                    raise SystemExit(f"{model_id} must inherit the GPT-6 Astra profile")
            parent_responses = profiles.get(
                "openai/gpt-5.6-sol", {}
            ).get("responses", {})
            parent = profiles["openai/gpt-5.6-sol"]
            astra = profiles["openai/gpt-6-astra"]
            if any("fast" in profile for profile in profiles.values()):
                raise SystemExit("Codex profiles retain the retired Fast setting")
            if parent.get("serviceTierCostMultipliers") != {"priority": 2}:
                raise SystemExit("Codex priority service tier cost multiplier changed unexpectedly")
            # Bundled Astra fields override extends; pin them explicitly to retain Lite.
            for field in ("responses", "tools", "compaction", "serviceTierCostMultipliers"):
                if astra.get(field) != parent.get(field):
                    raise SystemExit(f"GPT-6 Astra does not explicitly preserve Lite {field}")
            if any("endpoint" in profile.get("responses", {}) for profile in profiles.values()):
                raise SystemExit("Codex profiles retain deprecated endpoint overrides")
            for model_id in (
                "openai/gpt-6-astra",
                "openai/gpt-6-luna",
                "openai/gpt-6-sol",
            ):
                profile = profiles.get(model_id, {})
                responses = profile.get("responses", {})
                if (
                    profile.get("extends") != "openai/gpt-5.6-sol"
                    or responses.get("reasoningSummary") != "auto"
                    or responses.get(
                        "transport", parent_responses.get("transport")
                    ) != "auto"
                ):
                    raise SystemExit(
                        f"{model_id} Codex tool profile is incomplete"
                    )

else:
    print("Pi settings/profile and other template checks skipped: chezmoi unavailable")
PY

if command -v node >/dev/null 2>&1 && command -v pi >/dev/null 2>&1; then
    node --experimental-strip-types --experimental-import-meta-resolve --disable-warning=ExperimentalWarning \
        "$repo_dir/tests/check-pi-jev.mjs" "$(command -v pi)"
    node --experimental-import-meta-resolve \
        "$repo_dir/tests/check-pi-provider-urls.mjs" "$(command -v pi)"
else
    printf '%s\n' "Pi Jev/provider URL runtime checks skipped: node or pi unavailable"
fi

printf '%s\n' "Pi configs passed"
