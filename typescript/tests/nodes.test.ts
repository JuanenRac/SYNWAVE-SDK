// =============================================================================
// SYNWAVE - typescript/tests/nodes.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { test } from "node:test";
import { SynwaveClient } from "../src/client.ts";

test("the node calls ask their routes and confirm only when told to", async (context) => {
  const sent: { method: string; path: string; body: unknown }[] = [];
  context.mock.method(globalThis, "fetch", async (url: string | URL, init: RequestInit) => {
    sent.push({ method: init.method ?? "GET", path: new URL(url).pathname, body: init.body === undefined ? undefined : JSON.parse(String(init.body)) });
    return new Response(JSON.stringify({ status: "ok", data: { simulated: true, nodes: [] } }), { headers: { "content-type": "application/json" } });
  });
  const client = new SynwaveClient("http://127.0.0.1:1", "token");
  assert.deepEqual(await client.nodes(), { simulated: true, nodes: [] });
  await client.enrolNode("pa-1", "aa");
  await client.enrolNode("a/b", "aa", true);
  await client.removeNode("pa-1", true);
  assert.deepEqual(sent, [
    { method: "GET", path: "/api/nodes", body: undefined },
    { method: "POST", path: "/api/nodes/pa-1/enrol", body: { fingerprint: "aa", confirm: false } },
    { method: "POST", path: "/api/nodes/a%2Fb/enrol", body: { fingerprint: "aa", confirm: true } },
    { method: "POST", path: "/api/nodes/pa-1/delete", body: { confirm: true } },
  ]);
});
