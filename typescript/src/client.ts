// =============================================================================
// SYNWAVE - typescript/src/client.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
export class SynwaveClient {
  private readonly base: string;

  constructor(baseUrl = "http://127.0.0.1:8470") {
    const url = new URL(baseUrl);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      throw new Error("the server address must be http or https");
    }
    this.base = baseUrl.replace(/\/+$/, "");
  }

  health(): Promise<unknown> {
    return this.get("/api/health");
  }

  info(): Promise<unknown> {
    return this.get("/api/info");
  }

  private async get(path: string): Promise<unknown> {
    const response = await fetch(this.base + path, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) {
      throw new Error(`the server answered ${response.status}`);
    }
    return response.json();
  }
}
