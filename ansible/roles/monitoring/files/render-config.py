#!/usr/bin/env python3
"""Write config.yaml from secrets.env. Prints no secret values."""

import os
import sys
from pathlib import Path


def load_secrets(path):
    secrets = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        secrets[key.strip()] = value.strip().strip("\"")
    return secrets


def reject(value, name):
    if any(char in value for char in "\n\r\"\\"):
        print("%s has a character the config cannot quote" % name, file=sys.stderr)
        return False
    return True


def main():
    base = Path(sys.argv[1])
    secrets = load_secrets(base / "secrets.env")
    missing = [
        key
        for key in ("NTFY_TOPIC", "EXTERNAL_TOKEN", "HEALTHCHECKS_PING_URL")
        if not secrets.get(key)
    ]
    token = secrets.get("NTFY_TOKEN", "")
    if missing:
        print("missing " + ",".join(missing), file=sys.stderr)
        raise SystemExit(1)
    if token and not token.startswith("tk_"):
        print("ntfy token must start with tk_ or be empty", file=sys.stderr)
        raise SystemExit(1)
    for key in ("NTFY_TOPIC", "NTFY_TOKEN", "EXTERNAL_TOKEN", "HEALTHCHECKS_PING_URL"):
        if not reject(secrets.get(key, ""), key):
            raise SystemExit(1)
    template = (base / "config.yaml.template").read_text()
    token_line = ("    token: \"%s\"\n" % token) if token else ""
    rendered = (
        template.replace("__NTFY_TOPIC__", secrets["NTFY_TOPIC"])
        .replace("__NTFY_TOKEN_LINE__", token_line)
        .replace("__EXTERNAL_TOKEN__", secrets["EXTERNAL_TOKEN"])
        .replace("__HEALTHCHECKS_PING_URL__", secrets["HEALTHCHECKS_PING_URL"])
    )
    if any(marker in rendered for marker in ("__NTFY_TOPIC__", "__EXTERNAL_TOKEN__", "__HEALTHCHECKS_PING_URL__", "__NTFY_TOKEN_LINE__")):
        print("a placeholder was left in the config", file=sys.stderr)
        raise SystemExit(1)
    out = base / "config.yaml"
    out.write_text(rendered)
    os.chmod(out, 0o600)
    print("rendered")


if __name__ == "__main__":
    main()
