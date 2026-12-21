# =============================================================================
# SYNWAVE - examples/read_state.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Prints who the token is and the active alarms of a server on this computer.

The token comes from the environment variable SYNWAVE_TOKEN, never from the code.
"""
import os

from synwave_sdk.client import ApiError, SynwaveClient

client = SynwaveClient(token=os.environ["SYNWAVE_TOKEN"])
try:
    print(client.me())
    print(client.alarms())
except ApiError as error:
    print("The server refused:", error.code)
