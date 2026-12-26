# =============================================================================
# SYNWAVE - tests/test_contract.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Contract test: what the Python client sends is checked against the OpenAPI contract of the server API.
# No network and no real server: the transport is replaced by a double that only records the request.
# The contract is read from the sibling repositories (SYNWAVE-CORE, SYNWAVE-SERVER); when none is next to this
# repository the tests are skipped with a message that says so, they do not pass silently.
import io
import json
import os
import re
import unittest
from unittest import mock

from synwave_sdk import client as client_module
from synwave_sdk.client import SynwaveClient

HERE = os.path.dirname(os.path.abspath(__file__))
SIBLINGS = os.path.join(HERE, "..", "..")
# CI checks out the current main of both and names the folders; on a computer they are the sibling repositories.
CORE = os.environ.get("SYNWAVE_CORE_DIR") or os.path.join(SIBLINGS, "SYNWAVE-CORE")
SERVER = os.environ.get("SYNWAVE_SERVER_DIR") or os.path.join(SIBLINGS, "SYNWAVE-SERVER")
OPENAPI_CANDIDATES = {
    "SYNWAVE-CORE": os.path.join(CORE, "openapi", "synwave-server.yaml"),
    "SYNWAVE-SERVER": os.path.join(SERVER, "schemas", "synwave-server.yaml"),
}
COMMAND_SCHEMA = os.path.join(CORE, "schemas", "command.schema.json")

METHODS = ("get", "post", "put", "patch", "delete")
# Routes of the contract that the SDK does not cover yet. A new route in the contract that is in neither the
# client nor this set fails the test, so the SDK cannot fall behind the contract unnoticed.
NOT_COVERED = {}
SKIP_MESSAGE = "the OpenAPI contract is not next to this repository (SYNWAVE-CORE or SYNWAVE-SERVER); contract test skipped"


def parse_openapi(text):
    """Read paths, methods and the x-synwave-* keys of an OpenAPI file without a YAML library."""
    operations = {}
    path = method = None
    in_paths = False
    for line in text.splitlines():
        if re.match(r"^[A-Za-z]", line):
            in_paths = line.startswith("paths:")
            path = method = None
            continue
        if not in_paths:
            continue
        found = re.match(r"^  (/\S*):\s*$", line)
        if found:
            path, method = found.group(1), None
            continue
        found = re.match(r"^    (" + "|".join(METHODS) + r"):\s*$", line)
        if found and path:
            method = found.group(1).upper()
            operations[(path, method)] = {"query": [], "path": path}
            continue
        if path and method:
            op = operations[(path, method)]
            found = re.match(r"^      (operationId|x-synwave-action|x-synwave-target):\s*\"?([^\"]*?)\"?\s*$", line)
            if found:
                op[found.group(1)] = found.group(2)
            found = re.match(r"^        - name: (\w+)\s*$", line)
            if found:
                op["_last_name"] = found.group(1)
            if re.match(r"^          in: query\s*$", line) and "_last_name" in op:
                op["query"].append(op["_last_name"])
    return operations


def template_regex(path):
    return re.compile("^" + re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(path)) + "$")


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Recorder:
    """Stands in for urlopen: records each request and answers with a minimal valid envelope."""

    def __init__(self):
        self.requests = []

    def __call__(self, request, timeout=None):
        url = request.full_url
        path, _, query = url.partition("://")[2].partition("/")[2].partition("?")
        path = "/" + path
        body = json.loads(request.data) if request.data else None
        self.requests.append({"method": request.get_method(), "path": path, "query": query, "body": body})
        if path in ("/api/health", "/api/info"):
            data = {}
            return FakeResponse(json.dumps(data).encode())
        data = {"actor": "maria", "role": "operator", "permissions": [], "config_generation": 3}
        return FakeResponse(json.dumps({"request_id": "r", "status": "ok", "data": data}).encode())


def calls(sdk):
    """Every public client call that talks to the server, with the operationId it must reach."""
    return [
        ("getHealth", lambda: sdk.health()),
        ("getInfo", lambda: sdk.info()),
        ("getMe", lambda: sdk.me()),
        ("getSystem", lambda: sdk.system()),
        ("getCapabilities", lambda: sdk.capabilities()),
        ("getTransmitter", lambda: sdk.transmitter()),
        ("getTelemetry", lambda: sdk.telemetry()),
        ("getClock", lambda: sdk.clock()),
        ("getLevelCeiling", lambda: sdk.level_ceiling()),
        ("setLevelCeiling", lambda: sdk.set_level_ceiling(10.0, confirm=True)),
        ("getEquipment", lambda: sdk.equipment()),
        ("setEquipment", lambda: sdk.set_equipment(0, {"purpose": "FM"}, "test", confirm=True)),
        ("listAlarms", lambda: sdk.alarms()),
        ("getFmTelemetry", lambda: sdk.fm_telemetry()),
        ("getDabTelemetry", lambda: sdk.dab_telemetry()),
        ("getQuantityCatalog", lambda: sdk.quantity_catalog()),
        ("getHistory", lambda: sdk.history("pa.temperature", "1", "2030-01-01T00:00:00Z", "2030-01-01T01:00:00Z", 10)),
        ("exportHistory", lambda: sdk.export_history(["pa.temperature"], "2030-01-01T00:00:00Z", "2030-01-01T01:00:00Z")),
        ("getAnalyzer", lambda: sdk.analyzer()),
        ("getAnalyzerSpectrum", lambda: sdk.analyzer_spectrum()),
        ("getAnalyzerWaterfall", lambda: sdk.analyzer_waterfall()),
        ("getAnalyzerWaterfall", lambda: sdk.analyzer_waterfall(rows=60, cols=256)),
        ("getAnalyzerFm", lambda: sdk.analyzer_fm()),
        ("getAnalyzerDab", lambda: sdk.analyzer_dab()),
        ("getSettings", lambda: sdk.settings()),
        ("getSettingsCatalog", lambda: sdk.settings_catalog()),
        ("writeSettings", lambda: sdk.write_settings({"fm.1.rds_rt": "x"}, confirm=True)),
        ("rollbackSettings", lambda: sdk.rollback_settings(3)),
        ("getNotifications", lambda: sdk.notifications()),
        ("testNotification", lambda: sdk.test_notification("email")),
        ("getPreflight", lambda: sdk.preflight()),
        ("getMonthlyReport", lambda: sdk.monthly_report("2030-01")),
        ("getPreferences", lambda: sdk.preferences()),
        ("writePreferences", lambda: sdk.write_preferences({"language": "es"})),
        ("getConfigs", lambda: sdk.configs()),
        ("listEvents", lambda: sdk.events()),
        ("listEvents", lambda: sdk.events("boot-1", 7)),
        ("getOperation", lambda: sdk.operation("op-1")),
        ("listAuditEvents", lambda: sdk.audit_events()),
        ("verifyAuditTrail", lambda: sdk.verify_audit_trail()),
        ("exportAuditTrail", lambda: sdk.audit_export()),
        ("getConfigTransaction", lambda: sdk.config_transaction("txn-1")),
        ("createConfigTransaction", lambda: sdk.create_config_transaction({"rf.power": 1.0}, txn_id="txn-1")),
        ("stageConfigTransaction", lambda: sdk.stage_config_transaction("txn-1")),
        ("validateConfigTransaction", lambda: sdk.validate_config_transaction("txn-1")),
        ("prepareConfigTransaction", lambda: sdk.prepare_config_transaction("txn-1")),
        ("commitConfigTransaction", lambda: sdk.commit_config_transaction("txn-1")),
        ("abortConfigTransaction", lambda: sdk.abort_config_transaction("txn-1")),
        ("acknowledgeAlarm", lambda: sdk.acknowledge_alarm("alarm-1")),
        ("clearFault", lambda: sdk.clear_fault("alarm-1")),
        ("renewHoldover", lambda: sdk.renew_holdover(True)),
        ("getOutputs", lambda: sdk.outputs()),
        ("getDabMultiplex", lambda: sdk.dab_multiplex()),
        ("getDabMultiplex", lambda: sdk.dab_multiplex(2)),
        ("applyDabMultiplex", lambda: sdk.apply_dab_multiplex("[ensemble]", True)),
        ("revertDabMultiplex", lambda: sdk.revert_dab_multiplex(True)),
        ("setSimulatorFault", lambda: sdk.set_simulator_fault("fan_failure", True)),
        ("inhibitRf", lambda: sdk.inhibit_rf("test")),
        ("requestArm", lambda: sdk.arm_request("LOAD", 0, "boot-1")),
        ("requestActivate", lambda: sdk.activate_request("a-1", "sha256:0")),
        ("stopTransmitter", lambda: sdk.stop_transmitter("test")),
        ("getProgramme", lambda: sdk.programme()),
        ("getTimetable", lambda: sdk.timetable()),
        ("previewProgramme", lambda: sdk.preview_programme(3, "2030-01-01T00:00:00Z")),
        ("setTimetable", lambda: sdk.set_timetable(0, {})),
        ("overrideProgramme", lambda: sdk.override_programme({"radiotext": "x"}, 5)),
        ("releaseProgramme", lambda: sdk.release_programme()),
        ("getRds", lambda: sdk.rds()),
        ("getEws", lambda: sdk.ews()),
        ("orderEws", lambda: sdk.launch_ews(True)),
        ("setRdsSettings", lambda: sdk.set_rds_settings(0, {})),
        ("setTrafficAnnouncement", lambda: sdk.set_traffic_announcement(True, 5)),
        ("listPrograms", lambda: sdk.programs()),
        ("getProgram", lambda: sdk.program("fm1")),
        ("setPrograms", lambda: sdk.set_programs(0, [])),
        ("selectProgramSource", lambda: sdk.select_program_source("fm1", "auto")),
        ("getEmergencyFile", lambda: sdk.emergency_file("fm1")),
        ("setEmergencyFile", lambda: sdk.set_emergency_file("fm1", None)),
        ("listStreams", lambda: sdk.streams()),
        ("setStreams", lambda: sdk.set_streams(0, [])),
        ("listInputModules", lambda: sdk.input_modules()),
        ("authorizeInputModule", lambda: sdk.authorize_input_module("module-1", "f")),
        ("revokeInputModule", lambda: sdk.revoke_input_module("module-1")),
    ]


class ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = {}
        for name, path in OPENAPI_CANDIDATES.items():
            if os.path.exists(path):
                with open(path, encoding="utf-8", newline="") as handle:
                    cls.contracts[name] = handle.read().replace("\r\n", "\n")
        cls.operations = parse_openapi(next(iter(cls.contracts.values()))) if cls.contracts else {}

    def setUp(self):
        if not self.contracts:
            self.skipTest(SKIP_MESSAGE)

    def run_all(self):
        recorder = Recorder()
        sdk = SynwaveClient("http://127.0.0.1:8470", token="t")
        done = []
        with mock.patch.object(client_module, "urlopen", recorder):
            for operation_id, call in calls(sdk):
                before = len(recorder.requests)
                call()
                done.append((operation_id, recorder.requests[before:]))
        return done

    def find(self, request):
        base = request["path"]
        matches = [op for (path, method), op in self.operations.items()
                   if method == request["method"] and template_regex(path).match(base)]
        return matches

    def test_the_parser_reads_the_contract(self):
        self.assertGreaterEqual(len(self.operations), 20)
        ids = {op.get("operationId") for op in self.operations.values()}
        self.assertIn("inhibitRf", ids)
        self.assertIn("listEvents", ids)

    def test_both_copies_of_the_contract_are_the_same_when_both_are_present(self):
        if len(self.contracts) < 2:
            self.skipTest("only one copy of the contract is next to this repository; nothing to compare")
        first, second = self.contracts.values()
        self.assertEqual(first, second, "the copy of the server differs from the contract in the core repository")

    def test_each_request_reaches_the_route_it_means_to(self):
        for expected, requests in self.run_all():
            # A command call may first read who the caller is (once); the last request is the one that counts.
            request = requests[-1]
            matches = self.find(request)
            self.assertEqual(len(matches), 1, f"{expected}: {request['method']} {request['path']} is not one route of the contract")
            self.assertEqual(matches[0]["operationId"], expected, f"{request['method']} {request['path']}")

    def test_query_names_are_declared_by_the_route(self):
        for expected, requests in self.run_all():
            request = requests[-1]
            if not request["query"]:
                continue
            op = self.find(request)[0]
            names = {part.split("=")[0] for part in request["query"].split("&")}
            self.assertLessEqual(names, set(op["query"]), f"{expected}: query {names} not declared")

    def test_commands_carry_the_action_and_target_of_the_route(self):
        seen = 0
        for expected, requests in self.run_all():
            request = requests[-1]
            if request["method"] != "POST":
                continue
            op = self.find(request)[0]
            body = request["body"]
            self.assertEqual(body["action"], op["x-synwave-action"], expected)
            want = op["x-synwave-target"]
            if want == "{id}":
                parts = zip(op["path"].split("/"), request["path"].split("/"))
                want = next(real for template, real in parts if template == "{id}")
            elif want == "{parameters.alarm_id}":
                want = "alarm-1"
            elif want == "{parameters.channel}":
                want = "email"
            self.assertEqual(body["target"], want, expected)
            seen += 1
        self.assertGreaterEqual(seen, 8)

    def test_command_bodies_match_the_command_schema(self):
        if not os.path.exists(COMMAND_SCHEMA):
            self.skipTest("the command schema of SYNWAVE-CORE is not next to this repository; check skipped")
        with open(COMMAND_SCHEMA, encoding="utf-8") as handle:
            schema = json.load(handle)
        stamp = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")
        for expected, requests in self.run_all():
            request = requests[-1]
            if request["method"] != "POST":
                continue
            body = request["body"]
            self.assertLessEqual(set(schema["required"]), set(body), expected)
            if schema.get("additionalProperties") is False:
                self.assertLessEqual(set(body), set(schema["properties"]), f"{expected}: a field the schema does not allow")
            for key, value in body.items():
                spec = schema["properties"][key]
                if spec.get("type") == "string":
                    self.assertIsInstance(value, str, f"{expected}.{key}")
                    self.assertGreaterEqual(len(value), spec.get("minLength", 0), f"{expected}.{key}")
            self.assertRegex(body["timestamp_utc"], stamp)
            self.assertLessEqual(len(json.dumps(request["body"]).encode()), 16 * 1024)

    def test_the_client_covers_every_route_of_the_contract(self):
        covered = {expected for expected, _requests in self.run_all()}
        in_contract = {op["operationId"] for op in self.operations.values()}
        self.assertEqual(in_contract - covered - set(NOT_COVERED), set(),
                         "a route of the contract has no client call: add it or list it in NOT_COVERED with the reason")
        self.assertEqual(set(NOT_COVERED) - in_contract, set(), "NOT_COVERED names a route that is no longer in the contract")
        self.assertEqual(covered - in_contract, set(), "a client call reaches a route that is not in the contract")

    def test_only_the_fault_call_reaches_the_simulator_and_no_call_a_transmit_route(self):
        done = self.run_all()
        simulator = [expected for expected, requests in done if "/sim/" in requests[-1]["path"]]
        self.assertEqual(simulator, ["setSimulatorFault"])
        paths = {request["path"] for _e, requests in done for request in requests}
        self.assertFalse([p for p in paths if "transmit" in p.lower() and "/transmitter" not in p])


class RdsProfiles(unittest.TestCase):
    def test_rds2_is_the_last_of_five(self):
        from synwave_sdk.client import RDS_PROFILES

        self.assertEqual(RDS_PROFILES, ("basic", "intermediate", "advanced", "complete", "rds2"))


if __name__ == "__main__":
    unittest.main()
