// =============================================================================
// SYNWAVE - typescript/tests/mqtt.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// No broker and no network: the messages are fed by hand, as a client would deliver them.
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { MqttFollower, subscribeAll, TOPICS, type MqttItem } from "../src/mqtt.ts";

const BOOT = "boot-1";
const event = (sequence: number, boot = BOOT) => ({
  event_id: `e${sequence}`, event_type: "TEST", severity: "INFO", source: "t", timestamp_utc: "2000-01-01T00:00:00.000Z", boot_id: boot, sequence,
});
const feed = (follower: MqttFollower, name: keyof typeof TOPICS, body: unknown, retain = false) =>
  follower.feed(TOPICS[name].topic, typeof body === "string" || body instanceof Uint8Array ? body : JSON.stringify(body), retain);
const kinds = (items: MqttItem[]) => items.map((item) => item.kind);

test("it subscribes with the quality of service of the contract", () => {
  const calls: [string, number][] = [];
  subscribeAll((topic, qos) => calls.push([topic, qos]));
  assert.deepEqual(calls, [["synwave/server/status", 1], ["synwave/server/events", 1], ["synwave/server/alarms", 1], ["synwave/server/telemetry", 0]]);
});

test("the topics match the contract of the server when it is next to this repository", (context) => {
  const server = process.env.SYNWAVE_SERVER_DIR || fileURLToPath(new URL("../../../SYNWAVE-SERVER", import.meta.url));
  const path = join(server, "schemas", "synwave-server-async.yaml");
  if (!existsSync(path)) return context.skip("the contract of the server is not next to this repository");
  const text = readFileSync(path, "utf8");
  for (const { topic } of Object.values(TOPICS)) assert.ok(text.includes(`address: ${topic}\n`), topic);
  const found = [...text.matchAll(/qos: (\d)\n\s+retain: (true|false)/g)].map((match) => [Number(match[1]), match[2] === "true"]);
  assert.deepEqual(found, Object.values(TOPICS).map(({ qos, retain }) => [qos, retain]));
});

test("status and the last will", async () => {
  const follower = new MqttFollower();
  const ok = { service: "synwave-server", version: "0.0.1", status: "ok", transmit: "inhibited" };
  assert.equal(((await feed(follower, "status", ok, true))[0] as { status: string }).status, "ok");
  assert.equal(((await feed(follower, "status", { ...ok, status: "offline" }, true))[0] as { status: string }).status, "offline");
  assert.deepEqual(kinds(await feed(follower, "status", { ...ok, transmit: "armed" })), ["invalid"]);
});

test("the version of the contract", async () => {
  const follower = new MqttFollower();
  const ok = { service: "synwave-server", version: "0.0.3", status: "ok", transmit: "inhibited" };
  const read = async (body: unknown) => (await feed(follower, "status", body))[0] as { kind: string; contract?: string | null };
  assert.equal((await read(ok)).contract, null);
  for (const contract of ["1.0", "1.7"]) assert.equal((await read({ ...ok, contract })).contract, contract);
  for (const contract of ["2.0", "0.1", "1", "1.0.0", "", 1, null]) assert.equal((await read({ ...ok, contract })).kind, "invalid", String(contract));
});

test("events come once and in order", async () => {
  const follower = new MqttFollower();
  assert.deepEqual(kinds(await feed(follower, "events", event(4))), ["event"]);
  assert.deepEqual(await feed(follower, "events", event(4)), []);
  assert.deepEqual(await feed(follower, "events", event(3)), []);
  assert.deepEqual(kinds(await feed(follower, "events", event(5))), ["event"]);
});

test("a jump is filled from the API or reported", async () => {
  const asked: [string, number][] = [];
  const follower = new MqttFollower(async (boot, sequence) => {
    asked.push([boot, sequence]);
    return { snapshot_required: false, events: [event(2), event(3)] };
  });
  await feed(follower, "events", event(1));
  const items = await feed(follower, "events", event(4));
  assert.deepEqual(asked, [[BOOT, 1]]);
  assert.deepEqual(items.map((item) => item.kind === "event" ? [item.event.sequence, item.replayed] : null), [[2, true], [3, true], [4, false]]);
  const others = [new MqttFollower(), new MqttFollower(async () => ({ snapshot_required: true, events: [] })),
    new MqttFollower(async () => ({ snapshot_required: false, events: [event(2)] })), new MqttFollower(async () => { throw new Error("no route"); })];
  for (const other of others) {
    await feed(other, "events", event(1));
    const lost = await feed(other, "events", event(4));
    assert.ok(lost.some((item) => item.kind === "gap" && item.reason === "events_lost"));
    assert.equal((lost.at(-1) as { event: { sequence: number } }).event.sequence, 4);
  }
});

test("another boot is a gap", async () => {
  const follower = new MqttFollower();
  await feed(follower, "events", event(7));
  const items = await feed(follower, "events", event(0, "boot-2"));
  assert.deepEqual(kinds(items), ["gap", "event"]);
  assert.equal((items[0] as { reason: string }).reason, "restarted");
  assert.equal(follower.bootId, "boot-2");
});

test("alarms and telemetry", async () => {
  const follower = new MqttFollower();
  const body = { boot_id: BOOT, timestamp_utc: "2000-01-01T00:00:00.000Z" };
  assert.deepEqual((await feed(follower, "alarms", { ...body, alarms: [{ code: "X" }] }))[0], { kind: "alarms", ...body, alarms: [{ code: "X" }] });
  assert.deepEqual((await feed(follower, "telemetry", { ...body, readings: [] }))[0], { kind: "telemetry", ...body, readings: [] });
});

test("what does not match is reported and never thrown", async () => {
  const follower = new MqttFollower();
  const body = { boot_id: BOOT, timestamp_utc: "2000-01-01T00:00:00.000Z" };
  const { source: _source, ...withoutSource } = event(1);
  const bad: [keyof typeof TOPICS, unknown][] = [["events", "not json"], ["events", new Uint8Array([0xff, 0xfe])], ["events", []],
    ["events", { ...event(1), sequence: "1" }], ["events", { ...event(1), sequence: 1.5 }], ["events", { ...event(1), sequence: -1 }], ["events", withoutSource],
    ["alarms", { ...body, alarms: "x" }], ["telemetry", { ...body, readings: [1] }], ["telemetry", { readings: [] }]];
  for (const [name, payload] of bad) assert.deepEqual(kinds(await feed(follower, name, payload)), ["invalid"], JSON.stringify([name, payload]));
  assert.equal(follower.bootId, null);
});

test("a retained reading is refused and an unknown topic ignored", async () => {
  const follower = new MqttFollower();
  assert.deepEqual(kinds(await feed(follower, "events", event(1), true)), ["invalid"]);
  assert.equal(follower.sequence, null);
  assert.deepEqual(await follower.feed("other/topic", "{}"), []);
});
