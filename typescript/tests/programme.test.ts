// =============================================================================
// SYNWAVE - typescript/tests/programme.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// What the programme and RDS calls of the TypeScript client send, with fetch replaced by a double.
import assert from "node:assert/strict";
import { test } from "node:test";
import { SynwaveClient } from "../src/client.ts";

test("the programme and RDS calls send their route and only the parameters given", async (t) => {
  const sent: unknown[] = [];
  t.mock.method(globalThis, "fetch", async (input: string, init: RequestInit) => {
    const url = new URL(input);
    const body = typeof init.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : undefined;
    sent.push([init.method, url.pathname + url.search, body?.action, body?.target, body?.parameters]);
    return Response.json({ data: { actor: "maria" } });
  });
  const c = new SynwaveClient("http://127.0.0.1:1", "t");
  const last = async (call: Promise<unknown>) => { await call; return sent.at(-1); };
  const read = (path: string) => ["GET", "/api/v1/" + path, undefined, undefined, undefined];
  const order = (path: string, action: string, target: string, parameters?: object) =>
    ["POST", "/api/v1/" + path, action, target, parameters];

  assert.deepEqual(await last(c.programme()), read("programme"));
  assert.deepEqual(await last(c.timetable()), read("programme/timetable"));
  assert.deepEqual(await last(c.rds()), read("rds"));
  assert.deepEqual(await last(c.previewProgramme()), read("programme/preview"));
  assert.deepEqual(await last(c.previewProgramme(31, "2030-01-01T00:00:00Z")),
    read("programme/preview?days=31&from=2030-01-01T00%3A00%3A00Z"));
  assert.deepEqual(await last(c.setTimetable(2, { events: [] })),
    order("programme/timetable", "programme.timetable", "programme", { base_revision: 2, timetable: { events: [] } }));
  assert.deepEqual(await last(c.overrideProgramme({ dls: "d" })),
    order("programme/override", "programme.override", "programme", { changes: { dls: "d" } }));
  assert.deepEqual(await last(c.overrideProgramme({ dls: "d" }, 1)),
    order("programme/override", "programme.override", "programme", { changes: { dls: "d" }, minutes: 1 }));
  assert.deepEqual(await last(c.releaseProgramme()), order("programme/release", "programme.release", "programme"));
  assert.deepEqual(await last(c.setRdsSettings(0, { enabled: false })),
    order("rds/settings", "rds.settings", "rds", { base_revision: 0, settings: { enabled: false } }));
  assert.deepEqual(await last(c.setTrafficAnnouncement(false)), order("rds/traffic", "rds.traffic", "rds", { on: false }));
  assert.deepEqual(await last(c.setTrafficAnnouncement(true, { minutes: 5, station: "1234" })),
    order("rds/traffic", "rds.traffic", "rds", { on: true, minutes: 5, station: "1234" }));
});

test("the calls of the RDS sources and the level timetable send their route and body", async (t) => {
  const sent: unknown[] = [];
  t.mock.method(globalThis, "fetch", async (input: string, init: RequestInit) => {
    sent.push([init.method, new URL(input).pathname, typeof init.body === "string" ? JSON.parse(init.body) as unknown : undefined]);
    return Response.json({ data: {} });
  });
  const c = new SynwaveClient("http://127.0.0.1:1", "t");
  await c.rdsSources();
  await c.setRdsSources(1, []);
  await c.testRdsSource({ id: "a" });
  await c.grid();
  await c.importGrid();
  await c.previewGrid(3);
  await c.previewGrid();
  await c.setGrid(1, { enabled: false });
  await c.powerTimetable();
  await c.setPowerTimetable(2, { enabled: false });
  await c.setPowerLimit(3, null);
  assert.deepEqual(sent, [
    ["GET", "/api/rds/sources", undefined],
    ["POST", "/api/rds/sources", { base_revision: 1, sources: [] }],
    ["POST", "/api/rds/sources/test", { source: { id: "a" } }],
    ["GET", "/api/grid", undefined],
    ["GET", "/api/grid/import", undefined],
    ["GET", "/api/grid/preview", undefined],
    ["GET", "/api/grid/preview", undefined],
    ["POST", "/api/grid", { base_revision: 1, grid: { enabled: false } }],
    ["GET", "/api/power/timetable", undefined],
    ["POST", "/api/power/timetable", { base_revision: 2, timetable: { enabled: false } }],
    ["POST", "/api/power/limit", { base_revision: 3, max_level_db: null }],
  ]);
});

test("a password call waits longer than a reading: the server derives a key from the password", async (t) => {
  const waited: number[] = [];
  const real = AbortSignal.timeout.bind(AbortSignal);
  t.mock.method(AbortSignal, "timeout", (ms: number) => { waited.push(ms); return real(ms); });
  t.mock.method(globalThis, "fetch", async () => Response.json({ data: { token: "x" } }));
  const c = new SynwaveClient("http://127.0.0.1:1", "t");
  await c.login("maria", "secret");
  await c.createUser("ana", "viewer", "secret");
  await c.account();
  assert.deepEqual(waited, [30_000, 30_000, 5000]);
});
