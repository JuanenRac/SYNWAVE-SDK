// =============================================================================
// SYNWAVE - typescript/tests/stations.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// The station calls and the refusal of a level above the licensed limit, against a real SYNWAVE-SERVER. The station service
// of the server is replaced by a double on this computer that records what reaches it. SYNWAVE_SERVER_DIR names a built
// server; without it the test against it is skipped with a message that says so.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer as createHttpServer } from "node:http";
import { createServer, type AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { test } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import { ApiError, channelModes, STATION_SWITCHES, SynwaveClient } from "../src/client.ts";

const SERVER_DIR = process.env.SYNWAVE_SERVER_DIR ? resolve(process.env.SYNWAVE_SERVER_DIR) : "";
const SKIP = SERVER_DIR === "" ? "SYNWAVE_SERVER_DIR is not set; the test against a real server is skipped" : false;

const freePort = () => new Promise<number>((done) => {
  const probe = createServer();
  probe.listen(0, "127.0.0.1", () => {
    const { port } = probe.address() as AddressInfo;
    probe.close(() => done(port));
  });
});

test("channel modes are only those the service says", () => {
  const view = { report: { channel_modes: { "dab+": ["mono", "surround", "stereo"] } } };
  assert.deepEqual(channelModes(view, "dab+"), ["mono", "stereo"]);
  for (const silent of [view, { report: null }, { report: {} }, null]) assert.deepEqual(channelModes(silent, "dab"), []);
});

test("the licensed limit is read only from its own refusal", () => {
  const refusal = new ApiError(409, "INVALID_STATE", "", false,
    { reason: "above_licensed_limit", licensed_limit_db: -10, errors: [{ setting: "fm.1.level_db" }] });
  assert.equal(refusal.licensedLimitDb, -10);
  assert.equal(refusal.settingErrors[0]!.setting, "fm.1.level_db");
  const other = new ApiError(409, "INVALID_STATE", "", false, { licensed_limit_db: -10 });
  assert.equal(other.licensedLimitDb, undefined);
  assert.deepEqual(other.settingErrors, []);
});

test("the stations and the licensed limit against the server", { skip: SKIP, timeout: 60_000 }, async (t) => {
  const asked: { method: string; path: string; body: string }[] = [];
  const picture = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0]);
  const audio = new Uint8Array(1024).map((_, index) => index % 256);
  const double = createHttpServer((request, response) => {
    const pieces: Buffer[] = [];
    request.on("data", (piece: Buffer) => pieces.push(piece));
    request.on("end", () => {
      const path = request.url ?? "";
      asked.push({ method: request.method ?? "", path, body: Buffer.concat(pieces).toString("latin1") });
      if (path.endsWith("/logo") && request.method === "GET") response.writeHead(200, { "content-type": "image/png" }).end(picture);
      else if (path.startsWith("/listen/")) response.writeHead(200).end(audio);
      else response.writeHead(200).end(JSON.stringify({ channel_modes: { "dab+": ["stereo", "mono"], dab: ["stereo"] } }));
    });
  });
  await new Promise<void>((done) => double.listen(0, "127.0.0.1", done));
  const folder = mkdtempSync(join(tmpdir(), "synwave-sdk-"));
  writeFileSync(join(folder, "stations.token"), randomBytes(32).toString("base64url"));
  const tokens = { administrator: randomBytes(32).toString("base64url"), engineer: randomBytes(32).toString("base64url") };
  writeFileSync(join(folder, "security.json"), JSON.stringify({
    tokens: Object.entries(tokens).map(([role, token]) => ({ actor: role, role, token_sha256: createHash("sha256").update(token).digest("hex") })),
  }));
  const port = await freePort();
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith("SYNWAVE_")));
  const server = spawn(process.execPath, ["dist/server.mjs"], {
    cwd: SERVER_DIR,
    stdio: ["ignore", "ignore", "inherit"],
    env: {
      ...env, SYNWAVE_PORT: String(port), SYNWAVE_DATA_DIR: join(folder, "data"), SYNWAVE_SECURITY_FILE: join(folder, "security.json"),
      SYNWAVE_STATIONS_URL: `http://127.0.0.1:${(double.address() as AddressInfo).port}`,
      SYNWAVE_STATIONS_TOKEN_FILE: join(folder, "stations.token"),
    },
  });
  t.after(async () => {
    const gone = new Promise((done) => server.once("exit", done));
    if (server.kill()) await gone;
    double.closeAllConnections();
    double.close();
    rmSync(folder, { recursive: true, force: true });
  });
  const url = `http://127.0.0.1:${port}`;
  const sdk = new SynwaveClient(url, tokens.engineer);
  const admin = new SynwaveClient(url, tokens.administrator);
  for (let tries = 0; ; tries += 1) {
    try {
      await sdk.health();
      break;
    } catch (error) {
      if (tries > 200) throw error;
      await wait(100);
    }
  }

  const view = await sdk.stations();
  assert.equal(view.enabled, true);
  assert.deepEqual(Object.keys(view.switches).sort(), [...STATION_SWITCHES].sort());
  assert.deepEqual(channelModes(view, "dab+"), ["stereo", "mono"]);

  const reached = async (call: () => Promise<unknown>, method: string, path: string) => {
    asked.length = 0;
    await call();
    assert.deepEqual(asked.map((item) => `${item.method} ${item.path}`), [`${method} ${path}`]);
  };
  await reached(() => sdk.stationLevels(), "GET", "/levels");
  await reached(() => sdk.addStation({ name: "a", channel_mode: "mono", sbr: false }), "POST", "/stations");
  assert.deepEqual(JSON.parse(asked[0]!.body), { name: "a", channel_mode: "mono", sbr: false });
  await reached(() => sdk.changeStation(3, { name: "b" }), "PUT", "/stations/3");
  await reached(() => sdk.removeStation(3), "DELETE", "/stations/3");
  await reached(() => sdk.monitorStation(null), "POST", "/monitor");
  await reached(() => sdk.setEnsemble({ label: "x" }), "PUT", "/ensemble");
  await reached(() => sdk.setStationOutput(false), "POST", "/output");
  await reached(() => sdk.orderStations([2, 1]), "POST", "/order");
  await reached(() => sdk.stationSetup("duplicate", { name: "a", to: "b", overwrite: true }), "POST", "/setups");
  assert.deepEqual(JSON.parse(asked[0]!.body), { action: "duplicate", name: "a", to: "b", overwrite: true });
  await reached(() => sdk.previewStation(), "POST", "/preview");
  await reached(() => sdk.uploadStationLogo(3, picture), "PUT", "/stations/3/logo");
  await reached(() => sdk.removeStationLogo(3), "DELETE", "/stations/3/logo");
  assert.deepEqual(await sdk.stationLogo(3), picture);
  assert.deepEqual(new Uint8Array(await new Response(await sdk.listenStation(3)).arrayBuffer()), audio);

  assert.equal(((await sdk.setStationSwitches({ output: false })) as { switches: { output: boolean } }).switches.output, false);
  await assert.rejects(sdk.setStationOutput(true),
    (error: unknown) => error instanceof ApiError && error.reason === "feature_off" && error.details.feature === "output");
  await reached(() => sdk.setStationOutput(false), "POST", "/output");

  await admin.setPowerLimit(((await admin.powerTimetable()) as { revision: number }).revision, -10);
  await assert.rejects(sdk.writeSettings({ "fm.1.level_db": -3 }, { confirm: true }), (error: unknown) =>
    error instanceof ApiError && error.code === "INVALID_STATE" && error.licensedLimitDb === -10 &&
    error.settingErrors.map((item) => item.setting).join() === "fm.1.level_db");
});
