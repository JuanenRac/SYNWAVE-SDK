// =============================================================================
// SYNWAVE - typescript/tests/updates.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { test } from "node:test";
import { confirmationId, SynwaveClient } from "../src/client.ts";

test("the identifier of the first step is read, and nothing else is taken for one", () => {
  assert.equal(confirmationId({ confirmation: { id: "c-1", expires_at: "2000-01-01T00:00:00Z" } }), "c-1");
  for (const view of [null, undefined, {}, { confirmation: {} }, { confirmation: { id: 5 } }]) assert.equal(confirmationId(view), undefined);
});

test("an installation and a return send the identifier only on the second step", async (context) => {
  const sent: { path: string; body: unknown }[] = [];
  context.mock.method(globalThis, "fetch", async (url: string | URL, init: RequestInit) => {
    sent.push({ path: new URL(url).pathname, body: JSON.parse(String(init.body)) });
    return new Response(JSON.stringify({ status: "ok", data: {} }), { headers: { "content-type": "application/json" } });
  });
  const client = new SynwaveClient("http://127.0.0.1:1", "token");
  await client.installUpdate("p-1", true);
  await client.installUpdate("p-1", true, false, "c-1", "2000-01-01T01:00:00Z");
  await client.rollbackUpdate("server", true, "c-2");
  await client.cancelUpdate();
  assert.deepEqual(sent, [
    { path: "/api/admin/update/install", body: { plan_id: "p-1", confirm: true, downgrade: false } },
    { path: "/api/admin/update/install", body: { plan_id: "p-1", confirm: true, downgrade: false, confirmation: "c-1", at: "2000-01-01T01:00:00Z" } },
    { path: "/api/admin/update/rollback", body: { component: "server", confirm: true, confirmation: "c-2" } },
    { path: "/api/admin/update/cancel", body: {} },
  ]);
});
