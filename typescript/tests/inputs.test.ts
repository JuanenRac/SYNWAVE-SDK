// =============================================================================
// SYNWAVE - typescript/tests/inputs.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// What the calls of programs, streams and input modules send, with fetch replaced by a double.
import assert from "node:assert/strict";
import { test } from "node:test";
import { SynwaveClient } from "../src/client.ts";

test("the calls of programs, streams and input modules send their route and parameters", async (t) => {
  const sent: unknown[] = [];
  t.mock.method(globalThis, "fetch", async (input: string, init: RequestInit) => {
    const body = typeof init.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : undefined;
    sent.push([init.method, new URL(input).pathname, body?.action, body?.target, body?.parameters]);
    return Response.json({ data: { actor: "maria" } });
  });
  const c = new SynwaveClient("http://127.0.0.1:1", "t");
  const last = async (call: Promise<unknown>) => { await call; return sent.at(-1); };
  const read = (path: string) => ["GET", "/api/v1/" + path, undefined, undefined, undefined];
  const order = (path: string, action: string, target: string, parameters?: object) =>
    ["POST", "/api/v1/" + path, action, target, parameters];

  assert.deepEqual(await last(c.programs()), read("programs"));
  assert.deepEqual(await last(c.program("a/b")), read("programs/a%2Fb"));
  assert.deepEqual(await last(c.streams()), read("streams"));
  assert.deepEqual(await last(c.inputModules()), read("input-modules"));
  assert.deepEqual(await last(c.emergencyFile("fm1")), read("programs/fm1/emergency-file"));
  assert.deepEqual(await last(c.setPrograms(1, [])),
    order("programs", "programs.replace", "programs", { base_revision: 1, programs: [] }));
  assert.deepEqual(await last(c.setStreams(2, [])), order("streams", "streams.replace", "streams", { base_revision: 2, streams: [] }));
  assert.deepEqual(await last(c.selectProgramSource("fm1", "backup")),
    order("programs/fm1/source", "programs.source", "fm1", { source: "backup" }));
  assert.deepEqual(await last(c.setEmergencyFile("fm1", null)),
    order("programs/fm1/emergency-file", "programs.emergency", "fm1", { file: null }));
  assert.deepEqual(await last(c.authorizeInputModule("m", "f")),
    order("input-modules/m/authorize", "modules.authorize", "m", { fingerprint: "f" }));
  assert.deepEqual(await last(c.revokeInputModule("m")), order("input-modules/m/revoke", "modules.revoke", "m"));
});
