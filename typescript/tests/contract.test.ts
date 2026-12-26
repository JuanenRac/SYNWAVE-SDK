// =============================================================================
// SYNWAVE - typescript/tests/contract.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// Contract test: what the TypeScript client sends is checked against the OpenAPI contract of the server API.
// No network and no real server: fetch is replaced by a double that only records the request.
// The contract is read from the sibling repositories (SYNWAVE-CORE, SYNWAVE-SERVER); when none is next to this
// repository the tests are skipped with a message that says so, they do not pass silently.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test, type TestContext } from "node:test";
import { RDS_PROFILES, SynwaveClient } from "../src/client.ts";

const SIBLINGS = join(import.meta.dirname, "..", "..", "..");
// CI checks out the current main of both and names the folders; on a computer they are the sibling repositories.
const CORE = process.env.SYNWAVE_CORE_DIR || join(SIBLINGS, "SYNWAVE-CORE");
const SERVER = process.env.SYNWAVE_SERVER_DIR || join(SIBLINGS, "SYNWAVE-SERVER");
const OPENAPI_CANDIDATES: Record<string, string> = {
  "SYNWAVE-CORE": join(CORE, "openapi", "synwave-server.yaml"),
  "SYNWAVE-SERVER": join(SERVER, "schemas", "synwave-server.yaml"),
};
const COMMAND_SCHEMA = join(CORE, "schemas", "command.schema.json");

const METHODS = ["get", "post", "put", "patch", "delete"];
// Routes of the contract that the SDK does not cover yet. A new route in the contract that is in neither the
// client nor this object fails the test, so the SDK cannot fall behind the contract unnoticed.
const NOT_COVERED: Record<string, string> = {};
const SKIP_MESSAGE = "the OpenAPI contract is not next to this repository (SYNWAVE-CORE or SYNWAVE-SERVER); contract test skipped";

interface Operation {
  path: string;
  query: string[];
  lastName?: string;
  operationId?: string;
  "x-synwave-action"?: string;
  "x-synwave-target"?: string;
}

/** Read paths, methods and the x-synwave-* keys of an OpenAPI file without a YAML library. */
function parseOpenApi(text: string): Map<string, Operation> {
  const operations = new Map<string, Operation>();
  let path: string | undefined;
  let method: string | undefined;
  let inPaths = false;
  const methodLine = new RegExp("^    (" + METHODS.join("|") + "):\\s*$");
  for (const line of text.split("\n")) {
    if (/^[A-Za-z]/.test(line)) {
      inPaths = line.startsWith("paths:");
      path = method = undefined;
      continue;
    }
    if (!inPaths) continue;
    let found = /^ {2}(\/\S*):\s*$/.exec(line);
    if (found) {
      path = found[1];
      method = undefined;
      continue;
    }
    found = methodLine.exec(line);
    if (found && path) {
      method = found[1]!.toUpperCase();
      operations.set(`${method} ${path}`, { path, query: [] });
      continue;
    }
    if (path && method) {
      const op = operations.get(`${method} ${path}`)!;
      found = /^ {6}(operationId|x-synwave-action|x-synwave-target):\s*"?([^"]*?)"?\s*$/.exec(line);
      if (found) op[found[1] as "operationId" | "x-synwave-action" | "x-synwave-target"] = found[2]!;
      found = /^ {8}- name: (\w+)\s*$/.exec(line);
      if (found) op.lastName = found[1];
      if (/^ {10}in: query\s*$/.test(line) && op.lastName !== undefined) op.query.push(op.lastName);
    }
  }
  return operations;
}

/** Does the real path fit the template of the contract: same segments, a `{name}` segment takes any text. */
function fitsTemplate(template: string, real: string): boolean {
  const wanted = template.split("/");
  const given = real.split("/");
  if (wanted.length !== given.length) return false;
  return wanted.every((part, index) => (part.startsWith("{") && part.endsWith("}") ? given[index] !== "" : part === given[index]));
}

interface Recorded {
  method: string;
  path: string;
  query: string;
  body: Record<string, unknown> | undefined;
}

/** Stands in for fetch: records each request and answers with a minimal valid envelope. */
function recorder(requests: Recorded[]): typeof fetch {
  return (async (input: string | URL | Request, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input));
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : undefined;
    requests.push({ method: init?.method ?? "GET", path: url.pathname, query: url.search.replace(/^\?/, ""), body });
    if (url.pathname === "/api/health" || url.pathname === "/api/info") return Response.json({});
    const data = { actor: "maria", role: "operator", permissions: [], config_generation: 3 };
    return Response.json({ request_id: "r", status: "ok", data });
  }) as typeof fetch;
}

/** Every public client call that talks to the server, with the operationId it must reach. */
function calls(sdk: SynwaveClient): Array<[string, () => Promise<unknown>]> {
  return [
    ["getHealth", () => sdk.health()],
    ["getInfo", () => sdk.info()],
    ["getMe", () => sdk.me()],
    ["getSystem", () => sdk.system()],
    ["getCapabilities", () => sdk.capabilities()],
    ["getTransmitter", () => sdk.transmitter()],
    ["getClock", () => sdk.clock()],
    ["getLevelCeiling", () => sdk.levelCeiling()],
    ["setLevelCeiling", () => sdk.setLevelCeiling(10, true)],
    ["getEquipment", () => sdk.equipment()],
    ["setEquipment", () => sdk.setEquipment(0, { purpose: "FM" }, "test", true)],
    ["getTelemetry", () => sdk.telemetry()],
    ["listAlarms", () => sdk.alarms()],
    ["getFmTelemetry", () => sdk.fmTelemetry()],
    ["getDabTelemetry", () => sdk.dabTelemetry()],
    ["getQuantityCatalog", () => sdk.quantityCatalog()],
    ["getHistory", () => sdk.history("pa.temperature", { instance: "1", from: "2030-01-01T00:00:00Z", to: "2030-01-01T01:00:00Z", limit: 10 })],
    ["exportHistory", () => sdk.exportHistory({ metricIds: ["pa.temperature"], from: "2030-01-01T00:00:00Z", to: "2030-01-01T01:00:00Z" })],
    ["getAnalyzer", () => sdk.analyzer()],
    ["getAnalyzerSpectrum", () => sdk.analyzerSpectrum()],
    ["getAnalyzerWaterfall", () => sdk.analyzerWaterfall()],
    ["getAnalyzerWaterfall", () => sdk.analyzerWaterfall({ rows: 60, cols: 256 })],
    ["getAnalyzerFm", () => sdk.analyzerFm()],
    ["getAnalyzerDab", () => sdk.analyzerDab()],
    ["getSettings", () => sdk.settings()],
    ["getSettingsCatalog", () => sdk.settingsCatalog()],
    ["writeSettings", () => sdk.writeSettings({ "fm.1.rds_rt": "x" }, { confirm: true })],
    ["rollbackSettings", () => sdk.rollbackSettings({ baseGeneration: 3 })],
    ["getNotifications", () => sdk.notifications()],
    ["testNotification", () => sdk.testNotification("email")],
    ["getPreflight", () => sdk.preflight()],
    ["getMonthlyReport", () => sdk.monthlyReport("2030-01")],
    ["getPreferences", () => sdk.preferences()],
    ["writePreferences", () => sdk.writePreferences({ language: "es" })],
    ["getConfigs", () => sdk.configs()],
    ["listEvents", () => sdk.events()],
    ["listEvents", () => sdk.events("boot-1", 7)],
    ["getOperation", () => sdk.operation("op-1")],
    ["listAuditEvents", () => sdk.auditEvents()],
    ["verifyAuditTrail", () => sdk.verifyAuditTrail()],
    ["exportAuditTrail", () => sdk.auditExport()],
    ["getConfigTransaction", () => sdk.configTransaction("txn-1")],
    ["createConfigTransaction", () => sdk.createConfigTransaction({ "rf.power": 1.0 }, { txnId: "txn-1" })],
    ["stageConfigTransaction", () => sdk.stageConfigTransaction("txn-1")],
    ["validateConfigTransaction", () => sdk.validateConfigTransaction("txn-1")],
    ["prepareConfigTransaction", () => sdk.prepareConfigTransaction("txn-1")],
    ["commitConfigTransaction", () => sdk.commitConfigTransaction("txn-1")],
    ["abortConfigTransaction", () => sdk.abortConfigTransaction("txn-1")],
    ["acknowledgeAlarm", () => sdk.acknowledgeAlarm("alarm-1")],
    ["clearFault", () => sdk.clearFault("alarm-1")],
    ["renewHoldover", () => sdk.renewHoldover(true)],
    ["getOutputs", () => sdk.outputs()],
    ["getDabMultiplex", () => sdk.dabMultiplex()],
    ["getDabMultiplex", () => sdk.dabMultiplex(2)],
    ["applyDabMultiplex", () => sdk.applyDabMultiplex("[ensemble]", true)],
    ["revertDabMultiplex", () => sdk.revertDabMultiplex(true)],
    ["setSimulatorFault", () => sdk.setSimulatorFault("fan_failure", true)],
    ["inhibitRf", () => sdk.inhibitRf("test")],
    ["requestArm", () => sdk.armRequest("LOAD", { configGeneration: 0, bootId: "boot-1" })],
    ["requestActivate", () => sdk.activateRequest("a-1", "sha256:0")],
    ["stopTransmitter", () => sdk.stopTransmitter("test")],
    ["getProgramme", () => sdk.programme()],
    ["getTimetable", () => sdk.timetable()],
    ["previewProgramme", () => sdk.previewProgramme(3, "2030-01-01T00:00:00Z")],
    ["setTimetable", () => sdk.setTimetable(0, {})],
    ["overrideProgramme", () => sdk.overrideProgramme({ radiotext: "x" }, 5)],
    ["releaseProgramme", () => sdk.releaseProgramme()],
    ["getRds", () => sdk.rds()],
    ["getEws", () => sdk.ews()],
    ["orderEws", () => sdk.launchEws(true)],
    ["setRdsSettings", () => sdk.setRdsSettings(0, {})],
    ["setTrafficAnnouncement", () => sdk.setTrafficAnnouncement(true, { minutes: 5 })],
    ["listPrograms", () => sdk.programs()],
    ["getProgram", () => sdk.program("fm1")],
    ["setPrograms", () => sdk.setPrograms(0, [])],
    ["selectProgramSource", () => sdk.selectProgramSource("fm1", "auto")],
    ["getEmergencyFile", () => sdk.emergencyFile("fm1")],
    ["setEmergencyFile", () => sdk.setEmergencyFile("fm1", null)],
    ["listStreams", () => sdk.streams()],
    ["setStreams", () => sdk.setStreams(0, [])],
    ["listInputModules", () => sdk.inputModules()],
    ["authorizeInputModule", () => sdk.authorizeInputModule("module-1", "f")],
    ["revokeInputModule", () => sdk.revokeInputModule("module-1")],
  ];
}

const contracts: Record<string, string> = {};
for (const [name, path] of Object.entries(OPENAPI_CANDIDATES)) {
  if (existsSync(path)) contracts[name] = readFileSync(path, "utf-8").replaceAll("\r\n", "\n");
}
const first = Object.values(contracts)[0];
const operations = first === undefined ? new Map<string, Operation>() : parseOpenApi(first);

/** Runs every call against the recorder; the request that counts is the last one of each call. */
async function runAll(): Promise<Array<[string, Recorded]>> {
  const requests: Recorded[] = [];
  const original = globalThis.fetch;
  globalThis.fetch = recorder(requests);
  try {
    const sdk = new SynwaveClient("http://127.0.0.1:8470", "t");
    const done: Array<[string, Recorded]> = [];
    for (const [operationId, call] of calls(sdk)) {
      const before = requests.length;
      await call();
      // A command call may first read who the caller is (once); the last request is the one that counts.
      done.push([operationId, requests[requests.length - 1]!]);
      assert.ok(requests.length > before, operationId);
    }
    return done;
  } finally {
    globalThis.fetch = original;
  }
}

function find(request: Recorded): Operation[] {
  return [...operations.entries()]
    .filter(([key, op]) => key.startsWith(request.method + " ") && fitsTemplate(op.path, request.path))
    .map(([, op]) => op);
}

function skipWithoutContract(t: TestContext): boolean {
  if (Object.keys(contracts).length === 0) {
    t.skip(SKIP_MESSAGE);
    return true;
  }
  return false;
}

test("the parser reads the contract", (t) => {
  if (skipWithoutContract(t)) return;
  assert.ok(operations.size >= 20);
  const ids = new Set([...operations.values()].map((op) => op.operationId));
  assert.ok(ids.has("inhibitRf"));
  assert.ok(ids.has("listEvents"));
});

test("both copies of the contract are the same when both are present", (t) => {
  if (skipWithoutContract(t)) return;
  const copies = Object.values(contracts);
  if (copies.length < 2) {
    t.skip("only one copy of the contract is next to this repository; nothing to compare");
    return;
  }
  assert.equal(copies[0], copies[1], "the copy of the server differs from the contract in the core repository");
});

test("each request reaches the route it means to", async (t) => {
  if (skipWithoutContract(t)) return;
  for (const [expected, request] of await runAll()) {
    const matches = find(request);
    assert.equal(matches.length, 1, `${expected}: ${request.method} ${request.path} is not one route of the contract`);
    assert.equal(matches[0]!.operationId, expected, `${request.method} ${request.path}`);
  }
});

test("query names are declared by the route", async (t) => {
  if (skipWithoutContract(t)) return;
  for (const [expected, request] of await runAll()) {
    if (request.query === "") continue;
    const op = find(request)[0]!;
    for (const name of request.query.split("&").map((part) => part.split("=")[0]!)) {
      assert.ok(op.query.includes(name), `${expected}: query ${name} not declared`);
    }
  }
});

test("commands carry the action and target of the route", async (t) => {
  if (skipWithoutContract(t)) return;
  let seen = 0;
  for (const [expected, request] of await runAll()) {
    if (request.method !== "POST") continue;
    const op = find(request)[0]!;
    const body = request.body!;
    assert.equal(body.action, op["x-synwave-action"], expected);
    let want = op["x-synwave-target"];
    if (want === "{id}") {
      const real = request.path.split("/");
      const index = op.path.split("/").indexOf("{id}");
      want = real[index];
    } else if (want === "{parameters.alarm_id}") {
      want = "alarm-1";
    } else if (want === "{parameters.channel}") {
      want = "email";
    }
    assert.equal(body.target, want, expected);
    seen += 1;
  }
  assert.ok(seen >= 8);
});

test("command bodies match the command schema", async (t) => {
  if (skipWithoutContract(t)) return;
  if (!existsSync(COMMAND_SCHEMA)) {
    t.skip("the command schema of SYNWAVE-CORE is not next to this repository; check skipped");
    return;
  }
  const schema = JSON.parse(readFileSync(COMMAND_SCHEMA, "utf-8")) as {
    required: string[];
    additionalProperties?: boolean;
    properties: Record<string, { type?: string; minLength?: number }>;
  };
  const stamp = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/;
  for (const [expected, request] of await runAll()) {
    if (request.method !== "POST") continue;
    const body = request.body!;
    for (const key of schema.required) assert.ok(key in body, `${expected}: ${key} is required`);
    for (const [key, value] of Object.entries(body)) {
      if (schema.additionalProperties === false) assert.ok(key in schema.properties, `${expected}: a field the schema does not allow (${key})`);
      const spec = schema.properties[key];
      if (spec?.type === "string") {
        assert.equal(typeof value, "string", `${expected}.${key}`);
        assert.ok((value as string).length >= (spec.minLength ?? 0), `${expected}.${key}`);
      }
    }
    assert.match(body.timestamp_utc as string, stamp);
    assert.ok(Buffer.byteLength(JSON.stringify(body)) <= 16 * 1024);
  }
});

test("the client covers every route of the contract", async (t) => {
  if (skipWithoutContract(t)) return;
  const covered = new Set((await runAll()).map(([expected]) => expected));
  const inContract = new Set([...operations.values()].map((op) => op.operationId!));
  const notCovered = new Set(Object.keys(NOT_COVERED));
  const missing = [...inContract].filter((id) => !covered.has(id) && !notCovered.has(id));
  assert.deepEqual(missing, [], "a route of the contract has no client call: add it or list it in NOT_COVERED with the reason");
  assert.deepEqual([...notCovered].filter((id) => !inContract.has(id)), [], "NOT_COVERED names a route that is no longer in the contract");
  assert.deepEqual([...covered].filter((id) => !inContract.has(id)), [], "a client call reaches a route that is not in the contract");
});

test("only the fault call reaches the simulator and no call a transmit route", async (t) => {
  if (skipWithoutContract(t)) return;
  const done = await runAll();
  assert.deepEqual(done.filter(([, request]) => request.path.includes("/sim/")).map(([expected]) => expected), ["setSimulatorFault"]);
  const paths = new Set(done.map(([, request]) => request.path));
  assert.deepEqual([...paths].filter((p) => p.toLowerCase().includes("transmit") && !p.includes("/transmitter")), []);
});

test("the RDS editor has five profiles, rds2 the last", () => {
  assert.deepEqual([...RDS_PROFILES], ["basic", "intermediate", "advanced", "complete", "rds2"]);
});
