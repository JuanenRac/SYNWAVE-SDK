# =============================================================================
# SYNWAVE - tests/test_mute.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
import unittest

from synwave_sdk.client import mute_status, transmit_order_status


def view(status=None, rf="MUTED"):
    found = {"state": "STOPPED", "rf_condition": rf}
    if status is not None:
        found["mute_request"] = {"status": status}
    return found


class MuteStatusTest(unittest.TestCase):
    def test_it_is_read_from_every_shape_that_carries_a_transmitter(self):
        for shape in (view("REQUESTED"), {"transmitter": view("REQUESTED")}, {"command": {}, "resource": view("REQUESTED")}):
            self.assertEqual(mute_status(shape), "REQUESTED")

    def test_what_the_server_does_not_say_is_unknown(self):
        for shape in (None, [], {}, view(), {"mute_request": None}, view("DONE"), view(1)):
            self.assertEqual(mute_status(shape), "UNKNOWN", shape)

    def test_a_confirmation_needs_a_muted_rf_condition(self):
        self.assertEqual(mute_status(view("CONFIRMED")), "CONFIRMED")
        self.assertEqual(mute_status(view("CONFIRMED", "FAULT-MUTED")), "CONFIRMED")
        for rf in ("ACTIVE", "UNKNOWN", None):
            self.assertEqual(mute_status(view("CONFIRMED", rf)), "UNCONFIRMED")
        self.assertEqual(mute_status(view("UNCONFIRMED")), "UNCONFIRMED")


class TransmitOrderStatusTest(unittest.TestCase):
    def test_only_what_the_server_says_is_told(self):
        for status in ("REQUESTED", "CONFIRMED", "UNCONFIRMED", "REFUSED"):
            self.assertEqual(transmit_order_status({"resource": {"tx_request": {"status": status}}}), status)
        for shape in (None, {}, {"tx_request": None}, {"tx_request": {"status": "DONE"}}):
            self.assertEqual(transmit_order_status(shape), "UNKNOWN", shape)


if __name__ == "__main__":
    unittest.main()
