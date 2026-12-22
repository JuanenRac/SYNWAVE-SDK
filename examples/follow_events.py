# =============================================================================
# SYNWAVE - examples/follow_events.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Prints the events of a server on this computer until it is interrupted, and reconnects by itself.

The token comes from the environment variable SYNWAVE_TOKEN, never from the code.
"""
import os

from synwave_sdk.client import ApiError, SynwaveClient

client = SynwaveClient(token=os.environ["SYNWAVE_TOKEN"])
stream = client.follow_events()
try:
    for item in stream:
        if item["kind"] == "snapshot":
            print("state read again:", item["reason"], item["data"]["health"])
        elif item["kind"] == "event":
            print("event", item["event"]["sequence"], item["event"]["event_type"], "(missed)" if item["replayed"] else "")
except ApiError as error:
    print("The server refused:", error.code)
except KeyboardInterrupt:
    stream.close()
