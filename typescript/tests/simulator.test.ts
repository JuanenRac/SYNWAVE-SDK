// =============================================================================
// SYNWAVE - typescript/tests/simulator.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// Simulator faults and /metrics of the TypeScript client against a real SYNWAVE-SERVER. SYNWAVE_SERVER_DIR names a built
// server; without it the tests are skipped with a message that says so. Every password and token is made for the run.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { test, type TestContext } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import { ApiError, SynwaveClient } from "../src/client.ts";

const SERVER_DIR = process.env.SYNWAVE_SERVER_DIR ? resolve(process.env.SYNWAVE_SERVER_DIR) : "";
const SKIP = SERVER_DIR === "" ? "SYNWAVE_SERVER_DIR is not set; the tests against a real server are skipped" : false;

const digest = (value: string) => createHash("sha256").update(value).digest("hex");

const freePort = () => new Promise<number>((done) => {
  const probe = createServer();
  probe.listen(0, "127.0.0.1", () => {
    const { port } = probe.address() as AddressInfo;
    probe.close(() => done(port));
  });
});

/** A server of its own with `extra` in its environment, and a signed in client for a new person of each role asked. */
async function start(t: TestContext, extra: Record<string, string>) {
  const folder = mkdtempSync(join(tmpdir(), "synwave-sdk-"));
  const adminToken = randomBytes(32).toString("base64url");
  writeFileSync(join(folder, "security.json"), JSON.stringify({ tokens: [{ actor: "root", role: "administrator", token_sha256: digest(adminToken) }] }));
  const port = await freePort();
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith("SYNWAVE_")));
  const server = spawn(process.execPath, ["dist/server.mjs"], {
    cwd: SERVER_DIR,
    stdio: ["ignore", "ignore", "inherit"],
    env: { ...env, SYNWAVE_PORT: String(port), SYNWAVE_DATA_DIR: join(folder, "data"), SYNWAVE_SECURITY_FILE: join(folder, "security.json"), ...extra },
  });
  t.after(async () => {
    const gone = new Promise((done) => server.once("exit", done));
    if (server.kill()) await gone;
    rmSync(folder, { recursive: true, force: true });
  });
  const url = `http://127.0.0.1:${port}`;
  const admin = new SynwaveClient(url, adminToken);
  for (let tries = 0; ; tries += 1) {
    try {
      await admin.health();
      break;
    } catch (error) {
      if (tries > 200) throw error;
      await wait(100);
    }
  }
  const person = async (role: "engineer" | "viewer") => {
    const password = randomBytes(16).toString("base64url");
    await admin.createUser(role, role, password);
    const client = new SynwaveClient(url);
    await client.login(role, password);
    return client;
  };
  return { url, adminToken, person };
}

type Faults = { resource: { faults: string[] } };
const coded = (code: string) => (error: unknown) => error instanceof ApiError && error.code === code;

test("simulator faults are switched and the metrics read with their own token", { skip: SKIP, timeout: 60_000 }, async (t) => {
  const metricsToken = randomBytes(32).toString("base64url");
  const { url, adminToken, person } = await start(t, { SYNWAVE_SIMULATOR_CONTROL: "1", SYNWAVE_METRICS_TOKEN_SHA256: digest(metricsToken) });
  const engineer = await person("engineer");
  assert.ok(((await engineer.setSimulatorFault("fan_failure", true)) as Faults).resource.faults.includes("fan_failure"));
  assert.ok(!((await engineer.setSimulatorFault("fan_failure", false)) as Faults).resource.faults.includes("fan_failure"));
  await assert.rejects(engineer.setSimulatorFault("no_such_fault", true), coded("INVALID_SCHEMA"));
  await assert.rejects((await person("viewer")).setSimulatorFault("fan_failure", true), coded("PERMISSION_DENIED"));

  // Nothing of the client but the token given to the call: a client with no token reads the figures.
  const text = await new SynwaveClient(url).metrics(metricsToken);
  assert.match(text, /synwave_info\{/);
  assert.match(text, /simulated="true"/);
  await assert.rejects(new SynwaveClient(url, adminToken).metrics(adminToken), coded("UNAUTHENTICATED"));
  // The token of the metrics opens nothing else.
  await assert.rejects(new SynwaveClient(url, metricsToken).system(), coded("UNAUTHENTICATED"));
});

test("without the settings there is neither a fault route nor metrics", { skip: SKIP, timeout: 60_000 }, async (t) => {
  const { url, person } = await start(t, {});
  await assert.rejects((await person("engineer")).setSimulatorFault("fan_failure", true), coded("NOT_FOUND"));
  await assert.rejects(new SynwaveClient(url).metrics(randomBytes(32).toString("base64url")), (error: unknown) => error instanceof ApiError);
});
