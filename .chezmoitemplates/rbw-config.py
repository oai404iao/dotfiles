#!/usr/bin/env python3
import json
import sys


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def invalid_constant(value):
    raise ValueError("Non-finite JSON number")


def load_config(raw):
    try:
        config = json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant)
    except ValueError:
        sys.exit("Invalid rbw JSON")
    if not isinstance(config, dict):
        sys.exit("Expected an rbw configuration object")
    return config


account = load_config({{ . | mustToJson }})
urls = {"base_url", "identity_url", "ui_url", "notifications_url"}
if set(account) != urls | {"email"}:
    sys.exit("Unexpected rbw account fields")
if not isinstance(account["email"], str) or not account["email"]:
    sys.exit("Missing rbw account email")
if any(account[key] is not None and not isinstance(account[key], str) for key in urls):
    sys.exit("Invalid rbw service URL type")

raw = sys.stdin.read()
config = load_config(raw) if raw.strip() else {}
config.update(account)
config["lock_timeout"] = 86400
json.dump(config, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
