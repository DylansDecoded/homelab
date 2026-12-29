"""Intent: the approved Komodo plan publishes the dashboard only on a private
VPN address outside the house LAN, refuses sample credentials, and does not
enroll an agent until two-factor sign-in is confirmed.

The expected allow or refuse result is worked out here from those ranges,
not from the module under test.
"""

from __future__ import annotations

import importlib.util
import ipaddress
import random
import subprocess
import tempfile
import unittest
from pathlib import Path

ROLE = Path(__file__).resolve().parents[1]
MODULE_PATH = ROLE / "files" / "komodo_access.py"
REPO = ROLE.parents[2]

HOUSE_LAN = ipaddress.ip_network("10.1.20.0/24")
ALLOWED = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fc00::/7"),
)
SEED = 20261229
CASES = 400


def load_module():
    spec = importlib.util.spec_from_file_location("komodo_access", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expected_publishable(text: str) -> bool:
    if not isinstance(text, str) or not text or text != text.strip() or "/" in text:
        return False
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None) is not None:
        return False
    if ip in HOUSE_LAN:
        return False
    return any(ip in network for network in ALLOWED)


def random_ip(rng: random.Random, network: ipaddress._BaseNetwork) -> str:
    span = int(network.num_addresses)
    offset = rng.randrange(span)
    return str(network.network_address + offset)


class AddressRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def test_generated_addresses_follow_the_vpn_rule(self):
        rng = random.Random(SEED)
        classes = (
            "empty",
            "space",
            "hostname",
            "cidr",
            "mapped",
            "public-v4",
            "public-v6",
            "loopback",
            "unspecified",
            "link-local",
            "multicast",
            "house",
            "private-v4",
            "cgnat",
            "ula",
        )
        for index in range(CASES):
            kind = classes[index % len(classes)]
            address = generated_address(rng, kind)
            with self.subTest(index=index, kind=kind, address=address):
                self.assertEqual(self.mod.publishable(address), expected_publishable(address))

    def test_accepted_render_publishes_only_that_address(self):
        rng = random.Random(SEED)
        seen = 0
        for _ in range(80):
            address = random_ip(rng, ipaddress.ip_network("100.64.0.0/10"))
            if not expected_publishable(address):
                continue
            seen += 1
            compose = self.mod.render_core_compose(address)
            host = f"[{address}]" if ":" in address else address
            self.assertIn(f'"{host}:9120:9120"', compose)
            self.assertNotIn("0.0.0.0", compose)
            self.assertNotIn("10260:", compose)
            self.assertIn('DOCUMENTDB_USAGE_TELEMETRY: "false"', compose)
            self.assertIn("mem_limit: 500m", compose)
            self.assertIn("mem_limit: 1000m", compose)
            self.assertIn('KOMODO_DISABLE_USER_REGISTRATION: "true"', compose)
            self.assertNotIn("auto_update", compose)
            self.assertNotIn("changeme", compose)
            agent = self.mod.render_periphery_compose(address, "pi-media", "true")
            self.assertNotIn("\n    ports:\n", agent)
            self.assertIn("PERIPHERY_BIND_IP: 127.0.0.1", agent)
            self.assertIn('PERIPHERY_CORE_TLS_INSECURE_SKIP_VERIFY: "false"', agent)
        self.assertGreater(seen, 0)

    def test_ipv6_publish_line_is_bracketed(self):
        address = "fd00::1"
        self.assertTrue(expected_publishable(address))
        compose = self.mod.render_core_compose(address)
        self.assertIn('"[fd00::1]:9120:9120"', compose)
        self.assertIn("https://[fd00::1]:9120", compose)

    def test_refused_address_is_not_rendered(self):
        for address in ("", "10.1.20.94", "0.0.0.0", "1.1.1.1", "komodo.example"):
            with self.subTest(address=address):
                with self.assertRaises(ValueError):
                    self.mod.render_core_compose(address)
                with self.assertRaises(ValueError):
                    self.mod.render_periphery_compose(address, "pi-media", "true")


class EnrollmentAndSecrets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def test_enrollment_allows_only_the_exact_confirmation(self):
        allowed = {"true"}
        for value in ("true", "false", "True", "yes", "1", "", "true ", "TRUE"):
            with self.subTest(value=value):
                self.assertEqual(self.mod.enrollment_allowed(value), value in allowed)

    def test_sample_core_secrets_are_refused(self):
        good = {
            "KOMODO_DATABASE_USERNAME": "dbuser1",
            "KOMODO_DATABASE_PASSWORD": "a1b2c3d4e5f67890",
            "KOMODO_INIT_ADMIN_USERNAME": "operator1",
            "KOMODO_INIT_ADMIN_PASSWORD": "not-the-sample-1",
            "KOMODO_JWT_SECRET": "c" * 32,
            "KOMODO_WEBHOOK_SECRET": "d" * 32,
        }
        self.assertIsNone(self.mod.refused_core_secret(good))
        samples = {
            "KOMODO_DATABASE_USERNAME": "admin",
            "KOMODO_DATABASE_PASSWORD": "admin",
            "KOMODO_INIT_ADMIN_USERNAME": "admin",
            "KOMODO_INIT_ADMIN_PASSWORD": "changeme",
            "KOMODO_JWT_SECRET": "a_random_jwt_secret",
            "KOMODO_WEBHOOK_SECRET": "a_random_secret",
        }
        for key, sample in samples.items():
            values = dict(good)
            values[key] = sample
            with self.subTest(key=key):
                self.assertEqual(self.mod.refused_core_secret(values), key)

    def test_site_play_does_not_include_the_role(self):
        site = (REPO / "ansible" / "main.yaml").read_text()
        self.assertNotIn("komodo", site)

    def test_restore_refuses_a_key_stored_with_the_dump(self):
        script = ROLE / "files" / "komodo-restore"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "database"
            database.mkdir()
            key = database / "encryption.key"
            key.write_text("not-a-real-key")
            core_key = root / "core.key"
            core_key.write_text("not-a-real-core-key")
            result = subprocess.run(
                [
                    "sh",
                    str(script),
                    "--key",
                    str(key),
                    "--core-key",
                    str(core_key),
                    "--database",
                    str(database),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("inside the database backup", result.stderr)
            self.assertNotIn("not-a-real-key", result.stdout + result.stderr)


def generated_address(rng: random.Random, kind: str) -> str:
    if kind == "empty":
        return ""
    if kind == "space":
        return " 100.64.0.1"
    if kind == "hostname":
        return rng.choice(("komodo.example", "pi-media", "localhost"))
    if kind == "cidr":
        return "10.8.0.1/32"
    if kind == "mapped":
        return "::ffff:" + random_ip(rng, ipaddress.ip_network("10.8.0.0/24"))
    if kind == "public-v4":
        return random_ip(rng, ipaddress.ip_network("1.0.0.0/8"))
    if kind == "public-v6":
        return str(ipaddress.IPv6Address(rng.randrange(0x2000 << 112, 0x3FFF << 112)))
    if kind == "loopback":
        return rng.choice(("127.0.0.1", "::1"))
    if kind == "unspecified":
        return rng.choice(("0.0.0.0", "::"))
    if kind == "link-local":
        return random_ip(rng, ipaddress.ip_network("169.254.0.0/16"))
    if kind == "multicast":
        return random_ip(rng, ipaddress.ip_network("224.0.0.0/4"))
    if kind == "house":
        return random_ip(rng, HOUSE_LAN)
    if kind == "private-v4":
        return random_ip(rng, ipaddress.ip_network("10.8.0.0/24"))
    if kind == "cgnat":
        return random_ip(rng, ipaddress.ip_network("100.64.0.0/10"))
    if kind == "ula":
        return random_ip(rng, ipaddress.ip_network("fd00::/8"))
    raise AssertionError(kind)


if __name__ == "__main__":
    unittest.main()
