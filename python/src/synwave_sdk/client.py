# =============================================================================
# SYNWAVE - python/src/synwave_sdk/client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Client of the health and information endpoints."""
from __future__ import annotations

import json
from urllib.parse import urlsplit
from urllib.request import urlopen


class SynwaveClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8470", timeout: float = 5.0):
        if urlsplit(base_url).scheme not in ("http", "https"):
            raise ValueError("the server address must be http or https")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path: str) -> dict:
        with urlopen(self.base_url + path, timeout=self.timeout) as response:
            return json.load(response)

    def health(self) -> dict:
        return self._get("/api/health")

    def info(self) -> dict:
        return self._get("/api/info")
