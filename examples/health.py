# =============================================================================
# SYNWAVE - examples/health.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Prints the health of a server on this computer."""
from synwave_sdk.client import SynwaveClient

print(SynwaveClient().health())
