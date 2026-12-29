#!/usr/bin/env python3
"""Decide where Komodo may listen, and render the compose files that enforce it.

The house LAN is refused because home-and-away access is the private VPN only.
The encryption key is rendered onto a Core-only path because a shared keys
volume is readable by Periphery.
"""

from __future__ import annotations

import argparse
import ipaddress
import sys
from pathlib import Path

HOUSE_LAN = ipaddress.ip_network("10.1.20.0/24")
ALLOWED_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fc00::/7"),
)

CORE_IMAGE = (
    "ghcr.io/moghtech/komodo-core"
    "@sha256:65f4a1ee853be550f149459f4ac54818285f6662b1ce6d6e265046d06a829f57"
)
DATABASE_IMAGE = (
    "ghcr.io/documentdb/documentdb/documentdb-local"
    "@sha256:eb8eec260d56a42ada2c23ae25d9816c21963a54c0cb1ce72082fbbedd8504b3"
)
PERIPHERY_IMAGE = (
    "ghcr.io/moghtech/komodo-periphery"
    "@sha256:7fd0bf0abcd2ee9054fcb8f422c53a56110cdff8b3a8595caf4b19738e09d08f"
)

REFUSED_USERNAMES = {"admin"}
REFUSED_PASSWORDS = {"admin", "changeme"}
REFUSED_WEBHOOKS = {"", "a_random_secret"}
REFUSED_JWT = {"", "a_random_jwt_secret"}
REFUSED_ONBOARDING = {
    "",
    "MC4CAQAwBQYDK2VuBCIEIHPHNA/0M9ejFviE2y4dpyczAvnAwPWDQtGGGhEJ2G6K",
}

CORE_SECRET_KEYS = (
    "KOMODO_DATABASE_USERNAME",
    "KOMODO_DATABASE_PASSWORD",
    "KOMODO_INIT_ADMIN_USERNAME",
    "KOMODO_INIT_ADMIN_PASSWORD",
    "KOMODO_JWT_SECRET",
    "KOMODO_WEBHOOK_SECRET",
)


def publishable(address: str) -> bool:
    text = address.strip()
    if not text or text != address or "/" in text:
        return False
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None) is not None:
        return False
    if ip in HOUSE_LAN:
        return False
    return any(ip in network for network in ALLOWED_NETWORKS)


def publish_host(address: str) -> str:
    if not publishable(address):
        raise ValueError("refused address")
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        return f"[{ip}]"
    return str(ip)


def enrollment_allowed(confirmation: str) -> bool:
    return confirmation == "true"


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = _unquote(value.strip())
    return values


def _letters_digits(value: str) -> bool:
    return bool(value) and value.isalnum()


def refused_core_secret(values: dict[str, str]) -> str | None:
    for key in CORE_SECRET_KEYS:
        if key not in values:
            return key
    username = values["KOMODO_DATABASE_USERNAME"]
    password = values["KOMODO_DATABASE_PASSWORD"]
    admin_user = values["KOMODO_INIT_ADMIN_USERNAME"]
    admin_password = values["KOMODO_INIT_ADMIN_PASSWORD"]
    webhook = values["KOMODO_WEBHOOK_SECRET"]
    jwt = values["KOMODO_JWT_SECRET"]
    if not _letters_digits(username) or username in REFUSED_USERNAMES:
        return "KOMODO_DATABASE_USERNAME"
    if not _letters_digits(password) or password in REFUSED_PASSWORDS or len(password) < 16:
        return "KOMODO_DATABASE_PASSWORD"
    if not _letters_digits(admin_user) or admin_user in REFUSED_USERNAMES:
        return "KOMODO_INIT_ADMIN_USERNAME"
    if admin_password in REFUSED_PASSWORDS or len(admin_password) < 12:
        return "KOMODO_INIT_ADMIN_PASSWORD"
    if webhook in REFUSED_WEBHOOKS or len(webhook) < 32:
        return "KOMODO_WEBHOOK_SECRET"
    if jwt in REFUSED_JWT or len(jwt) < 32:
        return "KOMODO_JWT_SECRET"
    return None


def refused_periphery_secret(values: dict[str, str]) -> str | None:
    onboarded = values.get("PERIPHERY_ALREADY_ONBOARDED", "")
    key = values.get("PERIPHERY_ONBOARDING_KEY", "")
    if onboarded == "true" and not key:
        return None
    if key in REFUSED_ONBOARDING or len(key) < 16:
        return "PERIPHERY_ONBOARDING_KEY"
    return None


def _logging() -> str:
    return """    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
"""


def service_url(address: str, scheme: str) -> str:
    return f"{scheme}://{publish_host(address)}:9120"


def render_core_compose(address: str) -> str:
    host = publish_host(address)
    dashboard = service_url(address, "https")
    return f"""services:
  documentdb:
    image: {DATABASE_IMAGE}
    labels:
      komodo.skip: "true"
    restart: unless-stopped
    mem_limit: 1000m
{_logging()}    volumes:
      - documentdb-data:/data
    environment:
      USERNAME: ${{KOMODO_DATABASE_USERNAME:?}}
      PASSWORD: ${{KOMODO_DATABASE_PASSWORD:?}}
      DOCUMENTDB_USAGE_TELEMETRY: "false"

  core:
    image: {CORE_IMAGE}
    init: true
    labels:
      komodo.skip: "true"
    restart: unless-stopped
    mem_limit: 500m
{_logging()}    depends_on:
      - documentdb
    ports:
      - "{host}:9120:9120"
    env_file:
      - ./secrets.env
    environment:
      KOMODO_DATABASE_ADDRESS: documentdb:10260
      KOMODO_HOST: {dashboard}
      KOMODO_TITLE: Homelab
      KOMODO_SSL_ENABLED: "true"
      KOMODO_SSL_KEY_FILE: /config/ssl/key.pem
      KOMODO_SSL_CERT_FILE: /config/ssl/cert.pem
      KOMODO_DISABLE_USER_REGISTRATION: "true"
      KOMODO_DISABLE_LOCAL_USER_REGISTRATION: "true"
      KOMODO_ENABLE_NEW_USERS: "false"
      KOMODO_LOCAL_AUTH: "true"
      KOMODO_OIDC_ENABLED: "false"
      KOMODO_GITHUB_OAUTH_ENABLED: "false"
      KOMODO_GOOGLE_OAUTH_ENABLED: "false"
      KOMODO_TRUSTED_PROXIES: none
      KOMODO_RESOURCE_POLL_INTERVAL: 1-day
      KOMODO_TIMEZONE: America/New_York
      TZ: America/New_York
    volumes:
      - ./core-keys:/config/keys
      - ./tls:/config/ssl:ro
      - /var/backups/komodo/database:/backups

volumes:
  documentdb-data:
"""


def render_periphery_compose(address: str, server_name: str, confirmation: str) -> str:
    if not enrollment_allowed(confirmation):
        raise ValueError("enrollment refused")
    if not publishable(address):
        raise ValueError("refused address")
    if not server_name or server_name != server_name.strip() or "\n" in server_name:
        raise ValueError("refused server name")
    core = service_url(address, "wss")
    return f"""services:
  periphery:
    image: {PERIPHERY_IMAGE}
    init: true
    labels:
      komodo.skip: "true"
    restart: unless-stopped
    mem_limit: 512m
{_logging()}    env_file:
      - ./secrets.env
    environment:
      PERIPHERY_CORE_ADDRESS: {core}
      PERIPHERY_BIND_IP: 127.0.0.1
      PERIPHERY_CORE_TLS_INSECURE_SKIP_VERIFY: "false"
      PERIPHERY_CONNECT_AS: {server_name}
      PERIPHERY_INCLUDE_DISK_MOUNTS: /etc/hostname
      TZ: America/New_York
    volumes:
      - ./keys:/config/keys
      - ./ca-bundle.crt:/etc/ssl/certs/ca-certificates.crt:ro
      - /var/run/docker.sock:/var/run/docker.sock
      - /proc:/proc
      - /etc/komodo:/etc/komodo
"""


def write_trust_bundle(system_ca: Path, core_cert: Path, dest: Path) -> str:
    system = system_ca.read_text()
    core = core_cert.read_text()
    if not core.strip() or "PRIVATE KEY" in core:
        raise ValueError("refused certificate")
    content = system if system.endswith("\n") else system + "\n"
    content += core
    return write_if_changed(dest, content)


def write_if_changed(dest: Path, content: str) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.read_text() == content:
        return "same"
    dest.write_text(content)
    return "wrote"


def _print_secret_result(refused: str | None) -> int:
    if refused:
        print(f"refused: {refused}")
        return 1
    print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Komodo access checks")
    sub = parser.add_subparsers(dest="command", required=True)

    check_address = sub.add_parser("check-address")
    check_address.add_argument("address")

    check_enrollment = sub.add_parser("check-enrollment")
    check_enrollment.add_argument("confirmation")

    check_core = sub.add_parser("check-core-secrets")
    check_core.add_argument("path")

    check_agent = sub.add_parser("check-periphery-secrets")
    check_agent.add_argument("path")

    render_core = sub.add_parser("render-core")
    render_core.add_argument("--address", required=True)
    render_core.add_argument("--dest", required=True)

    render_agent = sub.add_parser("render-periphery")
    render_agent.add_argument("--address", required=True)
    render_agent.add_argument("--server-name", required=True)
    render_agent.add_argument("--confirmation", required=True)
    render_agent.add_argument("--dest", required=True)

    bundle = sub.add_parser("write-bundle")
    bundle.add_argument("--system-ca", required=True)
    bundle.add_argument("--core-cert", required=True)
    bundle.add_argument("--dest", required=True)

    args = parser.parse_args(argv)
    if args.command == "check-address":
        if not publishable(args.address):
            print("refused")
            return 1
        print("ok")
        return 0
    if args.command == "check-enrollment":
        if not enrollment_allowed(args.confirmation):
            print("refused")
            return 1
        print("ok")
        return 0
    if args.command == "check-core-secrets":
        values = parse_env(Path(args.path).read_text())
        return _print_secret_result(refused_core_secret(values))
    if args.command == "check-periphery-secrets":
        values = parse_env(Path(args.path).read_text())
        return _print_secret_result(refused_periphery_secret(values))
    if args.command == "render-core":
        content = render_core_compose(args.address)
        print(write_if_changed(Path(args.dest), content))
        return 0
    if args.command == "render-periphery":
        content = render_periphery_compose(
            args.address, args.server_name, args.confirmation
        )
        print(write_if_changed(Path(args.dest), content))
        return 0
    print(
        write_trust_bundle(
            Path(args.system_ca), Path(args.core_cert), Path(args.dest)
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
