// =============================================================================
// SYNWAVE - typescript/tests/client.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { SynwaveClient } from "../src/client.ts";

test("asks the health endpoint and reports a refusal", async () => {
  const server = createServer((request, response) => {
    response.statusCode = request.url === "/api/health" ? 200 : 404;
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ path: request.url }));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const client = new SynwaveClient(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`);
  try {
    assert.deepEqual(await client.health(), { path: "/api/health" });
    await assert.rejects(client.info(), /404/);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test("refuses other schemes", () => {
  assert.throws(() => new SynwaveClient("file:///etc/passwd"));
});
