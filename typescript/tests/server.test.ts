// =============================================================================
// SYNWAVE - typescript/tests/server.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// The TypeScript client against a real SYNWAVE-SERVER with its simulated subsystem. SYNWAVE_SERVER_DIR names a built server;
// without it the test is skipped with a message that says so. Every password and token is made for the run.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash, createHmac, randomBytes, randomInt } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { test } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import { ApiError, SynwaveClient } from "../src/client.ts";

const SERVER_DIR = process.env.SYNWAVE_SERVER_DIR ? resolve(process.env.SYNWAVE_SERVER_DIR) : "";
const SKIP = SERVER_DIR === "" ? "SYNWAVE_SERVER_DIR is not set; the test against a real server is skipped" : false;

function oneTimeCode(secret: string, offset = 0): string {
  let bits = "";
  for (const letter of secret) bits += "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(letter).toString(2).padStart(5, "0");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + offset));
  const mac = createHmac("sha1", key).update(counter).digest();
  const start = mac[mac.length - 1]! & 15;
  return String((mac.readUInt32BE(start) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

const freePort = () => new Promise<number>((done) => {
  const probe = createServer();
  probe.listen(0, "127.0.0.1", () => {
    const { port } = probe.address() as AddressInfo;
    probe.close(() => done(port));
  });
});

const refused = (reason: string) => (error: unknown) => error instanceof ApiError && error.reason === reason;

test("accounts, the second factor, users, backup and updates against the server", { skip: SKIP, timeout: 60_000 }, async (t) => {
  const folder = mkdtempSync(join(tmpdir(), "synwave-sdk-"));
  const adminToken = randomBytes(32).toString("base64url");
  writeFileSync(join(folder, "security.json"), JSON.stringify({
    tokens: [{ actor: "root", role: "administrator", token_sha256: createHash("sha256").update(adminToken).digest("hex") }],
  }));
  const port = await freePort();
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith("SYNWAVE_")));
  const server = spawn(process.execPath, ["dist/server.mjs"], {
    cwd: SERVER_DIR,
    stdio: ["ignore", "ignore", "inherit"],
    env: { ...env, SYNWAVE_PORT: String(port), SYNWAVE_DATA_DIR: join(folder, "data"), SYNWAVE_SECURITY_FILE: join(folder, "security.json"), SYNWAVE_PANEL_PIN: "1" },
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

  const password = randomBytes(16).toString("base64url");
  await admin.createUser("maria", "operator", password);

  const listener = new SynwaveClient(url);
  await listener.login("maria", password);
  for (const answer of [await listener.fmTelemetry(), await listener.dabTelemetry()]) {
    assert.ok((answer as { channels: { origin: string }[] }).channels.every((channel) => channel.origin === "SIMULATED"));
  }
  await listener.writeSettings({ "fm.1.rds_rt": "SDK test" });
  assert.equal(((await listener.settings()) as { values: Record<string, unknown> }).values["fm.1.rds_rt"], "SDK test");
  await listener.rollbackSettings({ confirm: true });
  assert.equal(((await listener.sessions()) as { sessions: unknown[] }).sessions.length, 1);
  assert.ok(Array.isArray(((await admin.allSessions()) as { sessions: unknown[] }).sessions));
  assert.ok(Array.isArray(((await admin.roles()) as { roles: unknown[] }).roles));
  await admin.signOutUser("maria");
  const user = new SynwaveClient(url);
  assert.equal((await user.login("maria", password)).role, "operator");
  await assert.rejects(user.users(), (error: unknown) => error instanceof ApiError && error.code === "PERMISSION_DENIED");

  const { secret } = await user.setupTwoFactor(password);
  await user.confirmTwoFactor(oneTimeCode(secret));
  await user.logout();
  await assert.rejects(user.login("maria", password), refused("code_required"));
  await user.login("maria", password, oneTimeCode(secret, 1));
  assert.equal((await user.account()).two_factor, true);
  const { recovery_codes } = await user.renewRecoveryCodes(password);
  await user.logout();
  await user.login("maria", password, recovery_codes[0]);
  await assert.rejects(new SynwaveClient(url).login("maria", password, recovery_codes[0]), refused("bad_code"));
  await user.stopTwoFactor(password);
  // The PIN of the screen: the screen asks with its own token and the answer is a short session of the person.
  const pin = String(randomInt(100_000_000)).padStart(8, "0");
  await user.setPin(password, pin);
  const session = await admin.pinLogin("maria", pin);
  assert.equal(session.actor, "maria");
  const panel = await admin.panel();
  assert.deepEqual([panel.pin, panel.arm, panel.idle_s, panel.commissioned], [true, false, 300, true]);
  await assert.rejects(admin.pinTouch(), (error: unknown) => error instanceof ApiError && error.code === "PERMISSION_DENIED");
  const person = new SynwaveClient(url, session.token);
  assert.deepEqual(await person.pinTouch(), { idle_s: 300 });
  await person.logout();
  await user.setPin(password, null);
  await assert.rejects(admin.pinLogin("maria", pin), refused("bad_credentials"));
  await user.changePassword(password, `${password}-new`);
  await admin.changeUser("maria", { resetTwoFactor: true });

  const backup = await admin.createBackup("a passphrase made for this run");
  assert.equal(((await admin.verifyBackup(backup, "a passphrase made for this run")) as { valid: boolean }).valid, true);
  assert.equal(((await admin.backupSchedule()) as { enabled: boolean }).enabled, false);
  await assert.rejects(admin.restoreBackup(backup, "a passphrase made for this run"), refused("confirmation_missing"));
  await assert.rejects(admin.deleteUser("maria"), refused("confirmation_missing"));
  await admin.deleteUser("maria", true);
  assert.equal(((await admin.users()) as { users: unknown[] }).users.length, 0);

  // The server panel; restarting is off unless the server is set for it.
  assert.equal(((await admin.serverInfo()) as { restart_available: boolean }).restart_available, false);
  assert.ok(Array.isArray(((await admin.serverLogs()) as { entries: unknown[] }).entries));
  assert.equal(((await admin.diagnostics()) as { format: string }).format, "synwave-diagnostics/1");
  await assert.rejects(admin.restartServer(true), refused("restart_disabled"));

  // The nodes: discovered and simulated; enrolling and removing need the administrator and a confirmation.
  type Nodes = { simulated: boolean; nodes: { node_id: string; fingerprint: string; enrolled: boolean; status: string }[] };
  const listed = (await admin.nodes()) as Nodes;
  assert.equal(listed.simulated, true);
  const { node_id, fingerprint, status } = listed.nodes[0]!;
  assert.equal(status, "discovered");
  await assert.rejects(admin.enrolNode(node_id, fingerprint), refused("confirmation_missing"));
  await assert.rejects(admin.enrolNode(node_id, "00000000", true), refused("fingerprint_mismatch"));
  const enrolled = (await admin.enrolNode(node_id, fingerprint, true)) as Nodes;
  assert.equal(enrolled.nodes.find((node) => node.node_id === node_id)?.enrolled, true);
  await assert.rejects(admin.removeNode(node_id), refused("confirmation_missing"));
  const removed = (await admin.removeNode(node_id, true)) as Nodes;
  assert.equal(removed.nodes.find((node) => node.node_id === node_id)?.enrolled, false);

  // Both ways of updating are off unless they are switched on.
  const updates = (await admin.updates()) as { upload: boolean; github: boolean };
  assert.deepEqual([updates.upload, updates.github], [false, false]);
  await assert.rejects(admin.checkGithubUpdate("server"), refused("disabled"));
  await assert.rejects(admin.uploadUpdate("synwave-server-9.0.0.tgz", new Uint8Array(8), "0"), refused("disabled"));
  await assert.rejects(admin.installUpdate("none", true), refused("disabled"));
  await assert.rejects(admin.rollbackUpdate("server", true), refused("disabled"));
});
