#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
modifier="$repo_dir/dot_config/rbw/modify_encrypted_private_config.json.tmpl.age"
test -f "$modifier"
test_root=$(mktemp -d /tmp/chezmoi-rbw-test.XXXXXX)
marker="$test_root/.rbw-test-root"
: >"$marker"

cleanup() {
    if [ "${test_root-}" != "${test_root#/tmp/chezmoi-rbw-test.}" ] &&
        [ -f "$marker" ]
    then
        /usr/bin/rm -rf -- "$test_root"
    else
        printf 'refusing unsafe rbw test cleanup: %s\n' "${test_root-}" >&2
        return 1
    fi
}
trap cleanup EXIT

python3 - "$repo_dir" "$modifier" "$test_root" <<'PY'
import json
import os
import pathlib
import subprocess
import sys

repo, modifier, root = map(pathlib.Path, sys.argv[1:])
prefix = '{{- template "rbw-config.py" `\n'
suffix = '\n` -}}\n'


def render(source):
    return subprocess.run(
        [
            "chezmoi", "--source", repo, "--config", "/dev/null",
            "--config-format", "toml", "execute-template",
        ],
        input=source, text=True, capture_output=True, check=True,
    ).stdout


account = {
    "email": "managed@example.invalid",
    "base_url": "https://vault.example.invalid/subpath/",
    "identity_url": None,
    "ui_url": None,
    "notifications_url": None,
}
script = root / "modify.py"
script.write_text(render(prefix + json.dumps(account) + suffix))
expected = {**account, "lock_timeout": 86400}
local = {
    "pinentry": "custom",
    "sync_interval": 0,
    "sso_id": "local",
    "client_cert_path": "/local/cert.pem",
    "futureOption": True,
}
old = dict.fromkeys(account, "old") | local | {"lock_timeout": 3600}


def merge(raw):
    return subprocess.run(
        [sys.executable, script], input=raw, text=True, capture_output=True, check=True,
    ).stdout


if json.loads(merge("")) != expected:
    raise SystemExit("wrong initial rbw configuration")
merged = merge(json.dumps(old))
if json.loads(merged) != (expected | local) or merge(merged) != merged:
    raise SystemExit("rbw merge changed local fields or failed to enforce managed values")
for invalid in ['{"email":null,"email":null}', '[]', '{']:
    result = subprocess.run([sys.executable, script], input=invalid, text=True, capture_output=True)
    if not result.returncode or result.stdout:
        raise SystemExit("invalid rbw config was overwritten")

identity = pathlib.Path.home() / ".config/chezmoi/age-identity.txt"
private = os.environ.get("CHECK_PRIVATE_CONFIG", "auto")
if private not in {"0", "1", "auto"}:
    raise SystemExit("CHECK_PRIVATE_CONFIG must be 0, 1, or auto")
if private == "1" or (private == "auto" and identity.is_file()):
    source = subprocess.check_output(["age", "-d", "-i", identity, modifier], text=True)
    payload = source.removeprefix(prefix).removesuffix(suffix)
    if source != prefix + payload + suffix or "`" in payload:
        raise SystemExit("invalid encrypted rbw template")
    # Validate the real account in memory without passing it in argv or writing it to disk.
    subprocess.run(
        [sys.executable, "-"], input=render(source), text=True, capture_output=True, check=True,
    )
PY

if grep -qxF '.config/rbw/' "$repo_dir/.chezmoiignore"; then
    printf '%s\n' "managed rbw config remains ignored" >&2
    exit 1
fi

mkdir -p "$test_root/bin"
cat >"$test_root/bin/tty" <<'EOF'
#!/bin/sh
printf '%s\n' /dev/pts/rbw-test
EOF
chmod +x "$test_root/bin/tty"

(
    PATH="$test_root/bin:/usr/bin:/bin"
    GPG_TTY="/dev/pts/stale"
    export PATH GPG_TTY

    . "$repo_dir/dot_config/shell/interactive.sh"
    [ "$GPG_TTY" = "/dev/pts/rbw-test" ]
)

printf '%s\n' "rbw config passed"
