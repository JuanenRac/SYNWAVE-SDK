// =============================================================================
// SYNWAVE - typescript/tests/gaps.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// Limits and failures of the clients: odd answers of the server and odd messages. No network and no broker.
import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, SynwaveClient } from "../src/client.ts";
import { MqttFollower, TOPICS, type MqttItem } from "../src/mqtt.ts";

const BOOT = "boot-1";
const event = (sequence: number, boot = BOOT) => ({
  event_id: `e${sequence}`, event_type: "TEST", severity: "INFO", source: "t", timestamp_utc: "2000-01-01T00:00:00.000Z", boot_id: boot, sequence,
});
const feed = (follower: MqttFollower, name: keyof typeof TOPICS, body: unknown, retain = false) =>
  follower.feed(TOPICS[name].topic, typeof body === "string" || body instanceof Uint8Array ? body : JSON.stringify(body), retain);
const kinds = (items: MqttItem[]) => items.map((item) => item.kind);

async function refusedWith(body: string, status = 500): Promise<ApiError> {
  const real = globalThis.fetch;
  globalThis.fetch = (async () => new Response(body, { status })) as typeof fetch;
  try {
    await new SynwaveClient("http://127.0.0.1:1", "t").alarms();
  } catch (error) {
    assert.ok(error instanceof ApiError, `not an ApiError: ${String(error)}`);
    return error;
  } finally {
    globalThis.fetch = real;
  }
  throw new Error("the call did not fail");
}

test("blockers are texts, and only when the server gave a list", () => {
  assert.deepEqual(new ApiError(423, "X", "", false, { blockers: ["A", 2] }).blockers, ["A", "2"]);
  assert.deepEqual(new ApiError(423, "X", "", false, { blockers: "A" }).blockers, []);
  assert.deepEqual(new ApiError(423, "X").blockers, []);
});

test("an answer that is not an envelope is unknown", async () => {
  for (const body of ["", "not json", "[]", "null", "7", '"text"', '{"error": null}', '{"error": []}', '{"error": "x"}', '{"error": {}}', '{"error": {"code": 5}}']) {
    const error = await refusedWith(body, 502);
    assert.deepEqual([error.status, error.code], [502, "UNKNOWN"], body);
  }
});

test("a refusal with odd details still has empty blockers", async () => {
  for (const details of ['"text"', '["blockers"]', "7", "null"]) {
    const error = await refusedWith(`{"error": {"code": "INTERLOCK_OPEN", "details": ${details}}}`, 423);
    assert.deepEqual([error.status, error.code], [423, "INTERLOCK_OPEN"], details);
    assert.deepEqual(error.blockers, [], details);
    assert.deepEqual(error.details, {}, details);
  }
});

test("only http and https addresses", () => {
  for (const address of ["ftp://host", "ws://host", "file:///etc/passwd"]) assert.throws(() => new SynwaveClient(address), address);
  assert.throws(() => new SynwaveClient(""));
});

test("the address of the event channel", () => {
  assert.equal(new SynwaveClient("http://h:8470").streamTarget().url, "ws://h:8470/ws");
  assert.equal(new SynwaveClient("https://h:9/base/path?x=1").streamTarget().url, "wss://h:9/ws");
});

test("a payload that cannot be read is invalid and never raised", async () => {
  const follower = new MqttFollower();
  for (const payload of [new Uint8Array([0xff, 0xfe]), new Uint8Array(), "", "{", "[]", "null", "7", '"text"']) {
    assert.deepEqual(kinds(await follower.feed(TOPICS.events.topic, payload)), ["invalid"], String(payload));
  }
  assert.deepEqual(await follower.feed("other/topic", "{}"), []);
});

test("the sequence must be a whole non-negative number", async () => {
  const follower = new MqttFollower();
  for (const number of [true, false, -1, 1.5, "3", null]) {
    assert.deepEqual(kinds(await feed(follower, "events", { ...event(1), sequence: number })), ["invalid"], String(number));
  }
  assert.deepEqual(kinds(await feed(follower, "events", event(0))), ["event"]);
  assert.equal(follower.sequence, 0);
});

test("alarms and readings must be lists of objects", async () => {
  const follower = new MqttFollower();
  const stamp = { boot_id: BOOT, timestamp_utc: "2000-01-01T00:00:00.000Z" };
  for (const [name, key] of [["alarms", "alarms"], ["telemetry", "readings"]] as const) {
    for (const bad of [null, {}, "x", [1], [{}, "x"], [[]]]) {
      assert.deepEqual(kinds(await feed(follower, name, { ...stamp, [key]: bad })), ["invalid"], `${name} ${JSON.stringify(bad)}`);
    }
    assert.deepEqual(kinds(await feed(follower, name, { ...stamp, [key]: [] })), [name]);
    assert.deepEqual(kinds(await feed(follower, name, { timestamp_utc: "t", [key]: [] })), ["invalid"]);
  }
});

test("only the status may be retained", async () => {
  const follower = new MqttFollower();
  assert.deepEqual(kinds(await feed(follower, "status", { service: "s", version: "0.0.1", status: "ok", transmit: "inhibited" }, true)), ["status"]);
  assert.deepEqual(kinds(await feed(follower, "events", event(1), true)), ["invalid"]);
  assert.equal(follower.bootId, null);
});

test("a jump with no fetch function is a gap and the event still comes", async () => {
  const follower = new MqttFollower();
  await feed(follower, "events", event(1));
  const items = await feed(follower, "events", event(5));
  assert.deepEqual(kinds(items), ["gap", "event"]);
  assert.equal(follower.sequence, 5);
});

test("a fetch that fails or answers badly is a gap", async () => {
  const fetches: ((boot: string, sequence: number) => Promise<unknown>)[] = [
    () => Promise.reject(new Error("down")),
    () => Promise.resolve(null),
    () => Promise.resolve([]),
    () => Promise.resolve("x"),
    () => Promise.resolve({ snapshot_required: true, events: [event(2)] }),
  ];
  for (const fetchEvents of fetches) {
    const follower = new MqttFollower(fetchEvents);
    await feed(follower, "events", event(1));
    assert.deepEqual(kinds(await feed(follower, "events", event(3))), ["gap", "event"]);
    assert.equal(follower.sequence, 3);
  }
});

test("the events fetched are checked one by one", async () => {
  const garbage = [null, "x", 7, {}, { sequence: "2" }, { sequence: true }, { sequence: 1 }, event(0), event(9), event(2)];
  const follower = new MqttFollower(() => Promise.resolve({ snapshot_required: false, events: garbage }));
  await feed(follower, "events", event(1));
  const items = await feed(follower, "events", event(3));
  assert.deepEqual(items.map((item) => (item.kind === "event" ? [item.event.sequence, item.replayed] : item.kind)), [[2, true], [3, false]]);
});

test("a fetch that leaves a hole is a gap after what it gave", async () => {
  const follower = new MqttFollower(() => Promise.resolve({ events: [event(2), event(4)] }));
  await feed(follower, "events", event(1));
  const items = await feed(follower, "events", event(5));
  assert.deepEqual(kinds(items), ["event", "event", "gap", "event"]);
});

test("another boot is a gap and starts again", async () => {
  const follower = new MqttFollower();
  await feed(follower, "events", event(8));
  assert.deepEqual(kinds(await feed(follower, "events", event(1, "boot-2"))), ["gap", "event"]);
  assert.equal(follower.bootId, "boot-2");
  assert.deepEqual(await feed(follower, "events", event(1, "boot-2")), []);
});
