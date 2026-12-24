# =============================================================================
# SYNWAVE - tests/test_server.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The Python client against a real SYNWAVE-SERVER with its simulated subsystem.

SYNWAVE_SERVER_DIR names a built server (`npm ci && npm run build`); without it these tests are skipped with a message
that says so. CI sets it to the current main of the server. Every password, token and key is made for the run.
"""
import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from synwave_sdk import client as client_module
from synwave_sdk.client import ApiError, SynwaveClient, confirmation_id, mute_status

SERVER_DIR = os.environ.get("SYNWAVE_SERVER_DIR", "")
SKIP = "SYNWAVE_SERVER_DIR is not set; the tests against a real server are skipped"
def one_time_code(secret: str, offset: int = 0) -> str:
    """RFC 6238 with SHA-1, 6 digits, 30 s."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", int(time.time() // 30) + offset), hashlib.sha1).digest()
    start = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[start:start + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def package(files: dict) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.USTAR_FORMAT) as archive:
        for name, text in files.items():
            data = text.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return out.getvalue()


@unittest.skipUnless(SERVER_DIR, SKIP)
class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_dir = Path(SERVER_DIR).resolve()
        if not (cls.server_dir / "dist" / "server.mjs").is_file():
            raise AssertionError("SYNWAVE_SERVER_DIR holds no built server (dist/server.mjs)")
        cls.node = shutil.which("node")
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        key = cls.folder / "release.pem"
        subprocess.run([cls.node, "-e", "const c=require('node:crypto');require('node:fs').writeFileSync(process.argv[1],"
                        "c.generateKeyPairSync('ed25519').privateKey.export({format:'pem',type:'pkcs8'}))", str(key)], check=True)
        cls.package_name = "synwave-server-999.0.0.tgz"
        cls.package = package({"dist/server.mjs": "// test\n", "package.json": json.dumps({"version": "999.0.0"}),
                               "package-lock.json": "{}"})
        archive = cls.folder / cls.package_name
        archive.write_bytes(cls.package)
        signed = subprocess.run([cls.node, str(cls.server_dir / "tools" / "sign_package.mjs"), "--key", str(key), str(archive)],
                                check=True, capture_output=True, text=True)
        public_key = re.search(r"public key: ([0-9a-f]{64})", signed.stdout).group(1)
        cls.signature = (cls.folder / (cls.package_name + ".sig")).read_text(encoding="utf-8")

        cls.admin_token = secrets.token_urlsafe(32)
        security = cls.folder / "security.json"
        security.write_text(json.dumps({"tokens": [{"actor": "root", "role": "administrator",
                                                    "token_sha256": hashlib.sha256(cls.admin_token.encode()).hexdigest()}]}),
                            encoding="utf-8")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = {key_: value for key_, value in os.environ.items() if not key_.startswith("SYNWAVE_")}
        env.update(SYNWAVE_PORT=str(port), SYNWAVE_DATA_DIR=str(cls.folder / "data"), SYNWAVE_SECURITY_FILE=str(security),
                   SYNWAVE_SAMPLE_PERIOD_MS="100", SYNWAVE_UPDATE_UPLOAD="1", SYNWAVE_UPDATE_SIMULATE="1",
                   SYNWAVE_UPDATE_PUBLIC_KEY=public_key, SYNWAVE_PANEL_PIN="1")
        process = subprocess.Popen([cls.node, "dist/server.mjs"], cwd=cls.server_dir, env=env, stdout=subprocess.DEVNULL)
        cls.addClassCleanup(cls._stop, process)
        cls.url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 20
        while True:
            try:
                SynwaveClient(cls.url).health()
                return
            except (URLError, OSError):
                if time.monotonic() > deadline or process.poll() is not None:
                    raise AssertionError("the server did not start") from None
                time.sleep(0.1)

    @staticmethod
    def _stop(process):
        process.terminate()
        process.wait(timeout=10)

    def admin(self):
        return SynwaveClient(self.url, token=self.admin_token)

    def new_user(self, role):
        name, password = f"{role[:4]}-{secrets.token_hex(4)}", secrets.token_urlsafe(16)
        self.admin().create_user(name, role, password)
        return name, password

    def refused(self, reason, call):
        with self.assertRaises(ApiError) as raised:
            call()
        self.assertEqual(raised.exception.reason, reason, str(raised.exception))
        return raised.exception

    def test_signing_in_roles_and_the_own_account(self):
        name, password = self.new_user("viewer")
        sdk = SynwaveClient(self.url)
        self.refused("bad_credentials", lambda: sdk.login(name, password + "x"))
        self.assertEqual(sdk.login(name, password)["role"], "viewer")
        account = sdk.account()
        self.assertEqual({key: account[key] for key in ("actor", "role", "kind", "two_factor")},
                         {"actor": name, "role": "viewer", "kind": "user", "two_factor": False})
        self.assertEqual(sdk.me()["actor"], name)
        for call in (sdk.users, sdk.updates, lambda: sdk.create_backup("a" * 20)):
            with self.assertRaises(ApiError) as raised:
                call()
            self.assertEqual(raised.exception.code, "PERMISSION_DENIED")
        changed = password + "-new"
        sdk.change_password(password, changed)
        sdk.logout()
        with self.assertRaises(ApiError) as raised:
            sdk.me()
        self.assertEqual(raised.exception.status, 401)
        sdk.login(name, changed)

    def test_the_programme_and_rds_change_and_nothing_transmits(self):
        sdk = SynwaveClient(self.url)
        sdk.login(*self.new_user("engineer"))
        before = sdk.transmitter()
        stored = sdk.timetable()
        sdk.set_timetable(stored["revision"], stored["timetable"])
        sdk.override_programme({"radiotext": "Test"}, minutes=5)
        self.assertEqual(sdk.programme()["programme"]["radiotext"], "Test")
        self.assertIsInstance(sdk.preview_programme(days=2), dict)
        sdk.release_programme()
        self.assertIsNone(sdk.programme()["override"])
        rds = sdk.rds()
        sdk.set_rds_settings(rds["revision"], {**rds["settings"], "enabled": True, "pi": "E123", "tp": True})
        sdk.set_traffic_announcement(True, minutes=1)
        sdk.set_traffic_announcement(False)
        after = sdk.transmitter()
        for key in ("rf_condition", "state"):
            self.assertEqual(after.get(key), before.get(key), key)

    def test_readings_history_and_settings(self):
        sdk = SynwaveClient(self.url)
        sdk.login(*self.new_user("operator"))
        for answer in (sdk.fm_telemetry(), sdk.dab_telemetry()):
            self.assertTrue(answer["channels"])
            self.assertTrue(all(channel["origin"] == "SIMULATED" for channel in answer["channels"]))
        metric = sdk.telemetry()["readings"][0]["metric_id"]
        self.assertIn(metric, [item["id"] for item in sdk.quantity_catalog()["quantities"]])
        self.assertEqual(sdk.history(metric, limit=5)["metric_id"], metric)
        self.assertTrue(sdk.export_history([metric])["csv"].startswith("timestamp_utc,metric_id,"))
        self.assertIn("settings", sdk.settings_catalog())
        key = "fm.1.rds_rt"
        before = sdk.settings()["values"][key]
        sdk.write_settings({key: "SDK test"})
        self.assertEqual(sdk.settings()["values"][key], "SDK test")
        sdk.rollback_settings(confirm=True)
        self.assertEqual(sdk.settings()["values"][key], before)
        with self.assertRaises(ApiError) as raised:
            sdk.write_settings({"no.such": 1})
        self.assertEqual(raised.exception.code, "INVALID_SCHEMA")
        self.assertEqual(sdk.transmitter()["transmit"], "inhibited")

    def test_sessions_and_roles(self):
        name, password = self.new_user("viewer")
        first, second = SynwaveClient(self.url), SynwaveClient(self.url)
        first.login(name, password)
        second.login(name, password)
        self.assertEqual(len(first.sessions()["sessions"]), 2)
        self.assertEqual(first.close_other_sessions()["closed"], 1)
        second.login(name, password)
        other = next(item for item in first.sessions()["sessions"] if not item["current"])
        self.assertEqual(first.close_session(other["id"])["closed"], 1)
        admin = self.admin()
        self.assertIn(name, [item["user"] for item in admin.all_sessions()["sessions"]])
        self.assertIn("viewer", [item["role"] for item in admin.roles()["roles"]])
        admin.sign_out_user(name)
        with self.assertRaises(ApiError) as raised:
            first.me()
        self.assertEqual(raised.exception.status, 401)

    def test_the_second_factor(self):
        name, password = self.new_user("operator")
        sdk = SynwaveClient(self.url)
        sdk.login(name, password)
        started = sdk.setup_two_factor(password)
        self.assertTrue(started["uri"].startswith("otpauth://totp/"))
        sdk.confirm_two_factor(one_time_code(started["secret"]))
        sdk.logout()
        self.refused("code_required", lambda: sdk.login(name, password))
        # A code is not accepted twice: the next one is inside the tolerance of the server.
        sdk.login(name, password, one_time_code(started["secret"], 1))
        self.assertTrue(sdk.account()["two_factor"])
        sdk.stop_two_factor(password)
        self.assertFalse(sdk.account()["two_factor"])

    def test_users_and_audit(self):
        name, password = self.new_user("viewer")
        admin = self.admin()
        self.assertIn(name, [user["name"] for user in admin.users()["users"]])
        admin.change_user(name, disabled=True)
        self.refused("bad_credentials", lambda: SynwaveClient(self.url).login(name, password))
        self.refused("confirmation_missing", lambda: admin.delete_user(name))
        admin.delete_user(name, confirm=True)
        self.assertNotIn(name, [user["name"] for user in admin.users()["users"]])
        actions = [entry["action"] for entry in admin.audit_events()["entries"]]
        for action in ("user.create", "user.change", "user.delete"):
            self.assertIn(action, actions)

    def test_backup_and_restore_keep_the_rf_muted(self):
        name, password = self.new_user("viewer")
        admin = self.admin()
        passphrase = secrets.token_urlsafe(24)
        backup = admin.create_backup(passphrase)
        self.assertNotIn(name, json.dumps(backup))
        admin.delete_user(name, confirm=True)
        answer = admin.inhibit_rf("restore")
        deadline = time.monotonic() + 10
        while mute_status(answer) != "CONFIRMED" and time.monotonic() < deadline:
            time.sleep(0.2)
            answer = admin.transmitter()
        self.assertEqual(mute_status(answer), "CONFIRMED")
        self.refused("confirmation_missing", lambda: admin.restore_backup(backup, passphrase))
        self.refused("wrong_passphrase", lambda: admin.restore_backup(backup, passphrase + "x", confirm=True))
        admin.restore_backup(backup, passphrase, confirm=True)
        self.assertIn(name, [user["name"] for user in admin.users()["users"]])
        self.assertIn(mute_status(admin.transmitter()), ("CONFIRMED", "UNCONFIRMED", "REQUESTED", "UNKNOWN"))
        self.assertEqual(admin.system()["transmitter"]["transmit"], "inhibited")
        SynwaveClient(self.url).login(name, password)

    def test_the_server_panel(self):
        admin = self.admin()
        self.assertFalse(admin.server_info()["restart_available"])
        self.assertIsInstance(admin.server_logs()["entries"], list)
        self.assertEqual(admin.diagnostics()["format"], "synwave-diagnostics/1")
        # Restarting is off unless the server is set for it, confirmed or not.
        self.refused("restart_disabled", admin.restart_server)
        self.refused("restart_disabled", lambda: admin.restart_server(confirm=True))
        name, password = self.new_user("viewer")
        viewer = SynwaveClient(self.url)
        viewer.login(name, password)
        with self.assertRaises(ApiError) as raised:
            viewer.server_logs()
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")

    def test_nodes_are_read_enrolled_and_removed(self):
        admin = self.admin()
        listed = admin.nodes()
        self.assertTrue(listed["simulated"])
        node = listed["nodes"][0]
        self.assertEqual((node["enrolled"], node["status"]), (False, "discovered"))
        node_id, fingerprint = node["node_id"], node["fingerprint"]
        before = admin.transmitter()

        name, password = self.new_user("viewer")
        viewer = SynwaveClient(self.url)
        viewer.login(name, password)
        self.assertEqual(viewer.nodes()["nodes"][0]["node_id"], node_id)
        with self.assertRaises(ApiError) as raised:
            viewer.enrol_node(node_id, fingerprint, confirm=True)
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")

        self.refused("confirmation_missing", lambda: admin.enrol_node(node_id, fingerprint))
        self.refused("fingerprint_mismatch", lambda: admin.enrol_node(node_id, "00000000", confirm=True))
        mine = next(item for item in admin.enrol_node(node_id, fingerprint, confirm=True)["nodes"] if item["node_id"] == node_id)
        self.assertEqual((mine["enrolled"], mine["enrolled_by"]), (True, "root"))
        self.refused("already_enrolled", lambda: admin.enrol_node(node_id, fingerprint, confirm=True))
        self.refused("confirmation_missing", lambda: admin.remove_node(node_id))
        mine = next(item for item in admin.remove_node(node_id, confirm=True)["nodes"] if item["node_id"] == node_id)
        self.assertFalse(mine["enrolled"])
        with self.assertRaises(ApiError) as raised:
            admin.remove_node(node_id, confirm=True)
        self.assertEqual(raised.exception.code, "NOT_FOUND")
        after = admin.transmitter()
        for key in ("rf_condition", "state"):
            self.assertEqual(after.get(key), before.get(key), key)

    def test_recovery_codes_sign_in_once_and_are_renewed(self):
        name, password = self.new_user("viewer")
        sdk = SynwaveClient(self.url)
        sdk.login(name, password)
        secret = sdk.setup_two_factor(password)["secret"]
        first = sdk.confirm_two_factor(one_time_code(secret))["recovery_codes"]
        sdk.logout()
        self.assertEqual(sdk.login(name, password, first[0])["recovery_codes_left"], len(first) - 1)
        second = sdk.renew_recovery_codes(password)["recovery_codes"]
        self.assertNotEqual(sorted(second), sorted(first))
        sdk.logout()
        self.refused("bad_code", lambda: sdk.login(name, password, first[1]))
        self.assertEqual(sdk.login(name, password, second[0])["recovery_codes_left"], len(second) - 1)

    def test_a_pin_session_of_the_screen(self):
        name, password = self.new_user("operator")
        user = SynwaveClient(self.url)
        user.login(name, password)
        pin = f"{secrets.randbelow(10**8):08d}"
        self.refused("bad_pin", lambda: user.set_pin(password, "12"))
        user.set_pin(password, pin)
        with self.assertRaises(ApiError) as raised:
            user.pin_login(name, pin)  # a person is not the screen
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")
        screen = self.admin()
        panel = screen.panel()
        self.assertEqual((panel["pin"], panel["arm"], panel["idle_s"], panel["commissioned"]), (True, False, 300, True))
        with self.assertRaises(ApiError) as raised:
            screen.pin_touch()  # the token of the screen is not a person
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")
        self.refused("bad_credentials", lambda: screen.pin_login(name, f"{(int(pin) + 1) % 10**8:08d}"))
        answer = screen.pin_login(name, pin)
        self.assertEqual((answer["actor"], answer["role"]), (name, "operator"))
        self.assertEqual(screen.me()["actor"], "root")
        session = SynwaveClient(self.url, token=answer["token"])
        me = session.me()
        self.assertEqual(me["actor"], name)
        self.assertNotIn("transmit", me["permissions"])
        self.assertEqual(session.pin_touch(), {"idle_s": 300})
        session.logout()
        user.set_pin(password, None)
        self.refused("bad_credentials", lambda: screen.pin_login(name, pin))

    def test_updates_by_package_and_from_github(self):
        admin = self.admin()
        self.assertTrue(admin.updates()["simulated"])
        self.refused("disabled", lambda: admin.check_github_update("server"))
        self.refused("bad_signature", lambda: admin.upload_update(self.package_name, self.package, "0" * 128))
        plan = admin.upload_update(self.package_name, self.package, self.signature)["plan"]
        self.assertEqual((plan["component"], plan["version"]), ("server", "999.0.0"))
        self.refused("confirmation_missing", lambda: admin.install_update(plan["plan_id"]))
        asked = admin.install_update(plan["plan_id"], confirm=True)
        self.assertIsNotNone(confirmation_id(asked))
        admin.install_update(plan["plan_id"], confirm=True, confirmation=confirmation_id(asked))
        installed = {entry["id"]: entry["installed"] for entry in admin.updates()["components"]}
        self.assertEqual(installed["server"], "999.0.0")
        self.refused("confirmation_missing", lambda: admin.rollback_update("server"))
        asked = admin.rollback_update("server", confirm=True)
        admin.rollback_update("server", confirm=True, confirmation=confirmation_id(asked))
        installed = {entry["id"]: entry["installed"] for entry in admin.updates()["components"]}
        self.assertNotEqual(installed["server"], "999.0.0")

    def test_the_client_has_a_call_for_every_account_and_update_route(self):
        source = self.server_dir / "src"
        admin = (source / "admin.ts").read_text(encoding="utf-8")
        update = (source / "update" / "routes.ts").read_text(encoding="utf-8")
        routes = {(method.upper(), path) for method, path in re.findall(r'\broute\("(get|post)", "([^"]+)"', admin)}
        routes |= {(method.upper(), path) for method, path in re.findall(r'router\.(get|post)\("([^"]+)"', admin)}
        routes |= {(method.upper(), "/admin/update" + path.rstrip("/"))
                   for method, path in re.findall(r'\broute\("(get|post)", "([^"]+)"', update)}
        maintenance = (source / "maintenance.ts").read_text(encoding="utf-8")
        routes |= {(method.upper(), "/admin/system" + path.rstrip("/"))
                   for method, path in re.findall(r'\broute\("(get|post)", "([^"]+)"', maintenance)}
        nodes = (source / "nodeRoutes.ts").read_text(encoding="utf-8")
        routes |= {("GET", "/nodes" + path.rstrip("/")) for path in re.findall(r'router\.get\("([^"]+)"', nodes)}
        routes |= {("POST", "/nodes" + path) for path in re.findall(r'\border\("([^"]+)"', nodes)}
        self.assertGreaterEqual(len(routes), 25)

        sent = []

        class Answer(io.BytesIO):
            def __exit__(self, *exc):
                return False

        def record(request, timeout=None):
            sent.append((request.get_method(), request.full_url.split("/api", 1)[1]))
            return Answer(json.dumps({"data": {"token": "s.x", "actor": "a"}}).encode())

        sdk = SynwaveClient("http://127.0.0.1:9", token="t")
        with mock.patch.object(client_module, "urlopen", record):
            sdk.login("u", "p")
            sdk.account()
            sdk.change_password("a", "b")
            sdk.setup_two_factor("p")
            sdk.confirm_two_factor("000000")
            sdk.stop_two_factor("p")
            sdk.renew_recovery_codes("p")
            sdk.set_pin("p", "123456")
            sdk.pin_login("u", "123456")
            sdk.panel()
            sdk.pin_touch()
            sdk.nodes()
            sdk.enrol_node("n", "f")
            sdk.remove_node("n")
            sdk.server_info()
            sdk.server_logs()
            sdk.diagnostics()
            sdk.restart_server()
            sdk.users()
            sdk.create_user("n", "viewer", "p")
            sdk.sessions()
            sdk.close_session("s")
            sdk.close_other_sessions()
            sdk.all_sessions()
            sdk.roles()
            sdk.sign_out_user("n")
            sdk.change_user("n", disabled=True)
            sdk.delete_user("n")
            sdk.create_backup("p")
            sdk.restore_backup({}, "p")
            sdk.verify_backup({}, "p")
            sdk.backup_schedule()
            sdk.updates()
            sdk.check_github_update("server")
            sdk.upload_update("f", b"", "s")
            sdk.install_update("p")
            sdk.rollback_update("server")
            sdk.cancel_update()
            sdk.logout()

        def covered(method, path):
            pattern = "^" + re.sub(r":\w+", "[^/]+", path) + "$"
            return any(method == used and re.match(pattern, url) for used, url in sent)

        missing = [f"{method} {path}" for method, path in sorted(routes) if not covered(method, path)]
        self.assertEqual(missing, [], "a route of the server has no client call")


if __name__ == "__main__":
    unittest.main()
