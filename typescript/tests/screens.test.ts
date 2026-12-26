// =============================================================================
// SYNWAVE - typescript/tests/screens.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// The calls for level meters, multiplex status, reception, calibration and pairing against their OpenAPI file, without a
// network: fetch is replaced by a double that records the request.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { SynwaveClient } from "../src/client.ts";

const CONTRACT = join(import.meta.dirname, "..", "..", "tools", "contracts", "screens.openapi.yaml");

/** "METHOD /path" -> operationId. */
function operations(): Map<string, string> {
  const found = new Map<string, string>();
  let path = "";
  let method = "";
  for (const line of readFileSync(CONTRACT, "utf8").split(/\r?\n/)) {
    const route = /^ {2}(\/\S*):$/.exec(line);
    if (route) path = route[1]!;
    const verb = /^ {4}(get|post):$/.exec(line);
    if (verb) method = verb[1]!.toUpperCase();
    const id = /^ {6}operationId: (\w+)$/.exec(line);
    if (id) found.set(`${method} ${path}`, id[1]!);
  }
  return found;
}

const STREAM = 'retry: 2000\nevent: hello\ndata: {"rate_hz":30}\n\nevent: levels\ndata: {"seq":1}\n\nevent: levels\ndata: {"seq":2}\n\n';

test("each screen and pairing call reaches its route of the contract", async (t) => {
  const asked: { method: string; path: string; query: string; body: unknown }[] = [];
  t.mock.method(globalThis, "fetch", async (input: string, init: RequestInit) => {
    const url = new URL(input);
    asked.push({ method: init.method ?? "GET", path: url.pathname, query: url.search,
      body: typeof init.body === "string" ? JSON.parse(init.body) : undefined });
    if (url.pathname !== "/api/levels/stream") return new Response(JSON.stringify({ data: {} }));
    // Cut in odd places, as a network does.
    const bytes = new TextEncoder().encode(STREAM);
    return new Response(new ReadableStream({
      start(controller) {
        for (let at = 0; at < bytes.length; at += 7) controller.enqueue(bytes.slice(at, at + 7));
        controller.close();
      },
    }));
  });
  const sdk = new SynwaveClient("http://127.0.0.1:8470", "t");
  const frames: unknown[] = [];
  const calls: [string, () => Promise<unknown>][] = [
    ["getLevels", () => sdk.levels({ kinds: ["station"], ids: ["station:3"] })],
    ["streamLevels", async () => { for await (const frame of sdk.followLevels({ rate: 30 })) frames.push(frame); }],
    ["getMuxStatus", () => sdk.muxStatus()],
    ["getBroadcast", () => sdk.broadcast()],
    ["getReception", () => sdk.reception()],
    ["switchReception", () => sdk.switchReception("multicast", false)],
    ["getCalibration", () => sdk.calibration()],
    ["calibrate", () => sdk.calibrate("save", { name: "roof", antenna: "dipole", attenuator_db: 10 })],
    ["getPairingSettings", () => sdk.pairingSettings()],
    ["setPairing", () => sdk.setPairing({ pairing: true })],
    ["makePairingCode", () => sdk.pairingCode()],
    ["readPairing", () => sdk.readPairing("a/b")],
  ];
  const contract = operations();
  const reached = new Set<string>();
  for (const [operation, call] of calls) {
    await call();
    const { method, path } = asked.at(-1)!;
    const found = contract.get(`${method} ${path}`)
      ?? (method === "GET" && /^\/api\/pairing\/[^/]+$/.test(path) ? contract.get("GET /api/pairing/{code}") : undefined);
    assert.equal(found, operation, `${method} ${path}`);
    reached.add(operation);
  }
  assert.deepEqual([...reached].sort(), [...contract.values()].sort());
  assert.deepEqual(frames, [{ seq: 1 }, { seq: 2 }]);
  assert.deepEqual(asked.filter((item) => item.method === "POST").map((item) => item.body), [
    { name: "multicast", value: false },
    { action: "save", name: "roof", antenna: "dipole", attenuator_db: 10 },
    { pairing: true },
    {},
  ]);
});

test("the RDS2 plan goes with the other settings and their revision", async (t) => {
  const sent: unknown[] = [];
  t.mock.method(globalThis, "fetch", async (_input: string, init: RequestInit) => {
    if (typeof init.body === "string") sent.push(JSON.parse(init.body).parameters);
    return new Response(JSON.stringify({ data: { revision: 4, settings: { pi: "1234" } } }));
  });
  await new SynwaveClient("http://127.0.0.1:8470", "t").setRds2(true, [2, 0, 0]);
  assert.deepEqual(sent, [{ base_revision: 4, settings: { pi: "1234", rds2: { on: true, levels_khz: [2, 0, 0] } } }]);
});
