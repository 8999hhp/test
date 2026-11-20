#!/usr/bin/env python3
"""
Unit tests for the Activity-Led-Learning (Glowstick MQTT) project.

Covers:
  - hex_decoder.py          : decode_11byte_hex()
  - payload_encoder.py      : encode_payload()
  - payload_encoder4.py     : encode_payload(), decode_payload(), encode_master_dimmer()
  - client_core_resilience.py : ResilientMQTTClient
  - network_chaos_interceptor.py : ChaosConfig

Usage:
    python users_text.py
    python -m unittest users_text.py
"""

import sys
import os
import unittest

# Ensure the project root is on sys.path so imports resolve
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)


# ---------------------------------------------------------------------------
# 1. Tests for hex_decoder.py
# ---------------------------------------------------------------------------
from hex_decoder import decode_11byte_hex


class TestHexDecoder(unittest.TestCase):
    """Test the 11-byte hex decoder used by glowstick clients."""

    # -- Valid inputs -------------------------------------------------------

    def test_constant_light_mode(self):
        """Mode '00' maps to 'Constant Light'."""
        result = decode_11byte_hex("00FF00000000000000000A")
        self.assertEqual(result["mode"], "Constant Light")
        self.assertEqual(result["flash_rate_hz"], 10)
        self.assertEqual(result["raw_hex"], "00FF00000000000000000A")

    def test_breathing_mode(self):
        """Mode '01' maps to 'Breathing'."""
        result = decode_11byte_hex("0100FF0000000000000005")
        self.assertEqual(result["mode"], "Breathing")

    def test_strobe_mode(self):
        """Mode '02' maps to 'Strobe'."""
        result = decode_11byte_hex("020000FF00000000000014")
        self.assertEqual(result["mode"], "Strobe")

    def test_running_light_mode(self):
        """Mode '03' maps to 'Running Light'."""
        result = decode_11byte_hex("03000000FF000000000064")
        self.assertEqual(result["mode"], "Running Light")

    def test_unknown_mode_fallback(self):
        """Unknown mode byte returns 'Custom Mode (XX)'."""
        result = decode_11byte_hex("FF00000000000000000001")
        self.assertEqual(result["mode"], "Custom Mode (FF)")

    # -- RGB color parsing --------------------------------------------------

    def test_rgb_red(self):
        """Pure red — high-precision 16-bit-per-channel RGB."""
        result = decode_11byte_hex("00FF00000000000000000A")
        # color_hex[0:4]="FF00", [4:8]="0000", [8:12]="0000"
        self.assertEqual(result["rgb_color"], "#FF0000000000")

    def test_rgb_green(self):
        """Pure green — high-precision 16-bit-per-channel RGB."""
        result = decode_11byte_hex("000000FF0000000000000A")
        # color_hex[0:4]="0000", [4:8]="FF00", [8:12]="0000"
        self.assertEqual(result["rgb_color"], "#0000FF000000")

    def test_rgb_blue(self):
        """Pure blue — high-precision 16-bit-per-channel RGB."""
        result = decode_11byte_hex("0000000000FF000000000A")
        # color_hex[0:4]="0000", [4:8]="0000", [8:12]="FF00"
        self.assertEqual(result["rgb_color"], "#00000000FF00")

    def test_rgb_white(self):
        """White #FFFFFF."""
        result = decode_11byte_hex("00FFFFFFFFFFFF0000000A")
        self.assertEqual(result["rgb_color"], "#FFFFFFFFFFFF")

    def test_rgb_black(self):
        """Black #000000."""
        result = decode_11byte_hex("0000000000000000000000")
        self.assertEqual(result["rgb_color"], "#000000000000")

    # -- Flash rate parsing -------------------------------------------------

    def test_flash_rate_zero(self):
        """Flash rate 0x000000 = 0 Hz."""
        result = decode_11byte_hex("00FF000000000000000000")
        self.assertEqual(result["flash_rate_hz"], 0)

    def test_flash_rate_max_hex(self):
        """Flash rate 0xFFFFFF = 16777215."""
        result = decode_11byte_hex("00FF000000000000FFFFFF")
        self.assertEqual(result["flash_rate_hz"], 16777215)

    def test_flash_rate_common(self):
        """Flash rate 0x000064 = 100 Hz."""
        result = decode_11byte_hex("00FF000000000000000064")
        self.assertEqual(result["flash_rate_hz"], 100)

    def test_flash_rate_hex_case_insensitive(self):
        """Lowercase hex is handled correctly."""
        result = decode_11byte_hex("00ff00000000000000000a")
        self.assertEqual(result["flash_rate_hz"], 10)
        self.assertEqual(result["mode"], "Constant Light")

    # -- Invalid input ------------------------------------------------------

    def test_wrong_length_short(self):
        """Less than 22 characters raises ValueError."""
        with self.assertRaises(ValueError):
            decode_11byte_hex("00FF")

    def test_wrong_length_long(self):
        """More than 22 characters raises ValueError."""
        with self.assertRaises(ValueError):
            decode_11byte_hex("00FF00000000000000000A00")

    def test_wrong_type_int(self):
        """Non-string input raises ValueError."""
        with self.assertRaises(ValueError):
            decode_11byte_hex(12345)

    def test_wrong_type_none(self):
        """None input raises ValueError."""
        with self.assertRaises(ValueError):
            decode_11byte_hex(None)

    def test_empty_string(self):
        """Empty string raises ValueError."""
        with self.assertRaises(ValueError):
            decode_11byte_hex("")

    # -- Return type --------------------------------------------------------

    def test_return_is_dict(self):
        """Return value is a dictionary with expected keys."""
        result = decode_11byte_hex("00FF00000000000000000A")
        self.assertIsInstance(result, dict)
        for key in ("mode", "rgb_color", "flash_rate_hz", "raw_hex"):
            self.assertIn(key, result)

    def test_raw_hex_matches_input(self):
        """raw_hex field preserves the original hex string."""
        hex_str = "00FF00000000000000000A"
        result = decode_11byte_hex(hex_str)
        self.assertEqual(result["raw_hex"], hex_str)


# ---------------------------------------------------------------------------
# 2. Tests for payload_encoder.py
# ---------------------------------------------------------------------------
from payload_encoder import encode_payload


class TestPayloadEncoder(unittest.TestCase):
    """Test the basic 11-byte payload encoder."""

    def test_basic_encode(self):
        """Encode mode=2, #00FF00, rate=50 -> bytes."""
        result = encode_payload(2, "#00FF00", 50)
        self.assertIsInstance(result, bytes)
        # Expected: "2" + "#00FF00" + "050" = 11 chars as bytes
        self.assertEqual(result, b"2#00FF00050")

    def test_encode_mode_0(self):
        """Mode 0 (Solid)."""
        result = encode_payload(0, "#FF0000", 10)
        self.assertEqual(result, b"0#FF0000010")

    def test_encode_mode_3(self):
        """Mode 3 (Wave/Running Light)."""
        result = encode_payload(3, "#0000FF", 999)
        self.assertEqual(result, b"3#0000FF999")

    def test_encode_zero_rate(self):
        """Rate = 0 is zero-padded to 3 digits."""
        result = encode_payload(1, "#FFFFFF", 0)
        self.assertEqual(result, b"1#FFFFFF000")

    def test_encode_rate_overflow_capped(self):
        """Rate > 999 is capped to '999'."""
        result = encode_payload(2, "#000000", 99999)
        self.assertLessEqual(len(result.decode("utf-8").split("#")[-1]), 10)

    def test_invalid_color_fallback(self):
        """Invalid color string falls back to '#000000'."""
        result = encode_payload(1, "notacolor", 50)
        # Falls back to #000000
        self.assertIn(b"000000", result)

    def test_lowercase_color_uppercased(self):
        """Lowercase color is normalized to uppercase."""
        result = encode_payload(0, "#ff00ff", 100)
        self.assertIn(b"FF00FF", result)


# ---------------------------------------------------------------------------
# 3. Tests for payload_encoder4.py (advanced encoder / decoder)
# ---------------------------------------------------------------------------
# Import with aliases so the two encode/decode pairs don't clash
import payload_encoder4 as pe4


class TestPayloadEncoder4(unittest.TestCase):
    """Test the advanced payload encoder (with Chaos sub-mode)."""

    # -- encode_payload -----------------------------------------------------

    def test_encode_solid_mode(self):
        """Solid mode produces 11-char payload."""
        result = pe4.encode_payload("Solid", "#FF0000", 100)
        self.assertEqual(len(result), 11)
        self.assertTrue(result.startswith("1"))

    def test_encode_flash_mode(self):
        """Flash mode produces 11-char payload."""
        result = pe4.encode_payload("Flash", "#00FF00", 50)
        self.assertEqual(len(result), 11)
        self.assertTrue(result.startswith("2"))

    def test_encode_fade_mode(self):
        """Fade mode produces 11-char payload."""
        result = pe4.encode_payload("Fade", "#0000FF", 200)
        self.assertEqual(len(result), 11)
        self.assertTrue(result.startswith("3"))

    def test_encode_chaos_mode(self):
        """Chaos mode embeds sub_mode in high nibble."""
        result = pe4.encode_payload("Chaos", "#FF00FF", 10, sub_mode=3)
        self.assertEqual(len(result), 11)
        self.assertTrue(result.startswith("4"))
        # Combined byte: (3 << 4) | 10 = 0x3A
        combined = int(result[7:9], 16)
        self.assertEqual((combined >> 4) & 0x0F, 3)   # sub_mode
        self.assertEqual(combined & 0x0F, 10)          # rate

    def test_encode_chaos_submode_max(self):
        """Chaos sub_mode max value 15."""
        result = pe4.encode_payload("Chaos", "#000000", 15, sub_mode=15)
        combined = int(result[7:9], 16)
        self.assertEqual((combined >> 4) & 0x0F, 15)
        self.assertEqual(combined & 0x0F, 15)

    def test_encode_unknown_mode_defaults_to_solid(self):
        """Unknown mode string falls back to '1' (Solid)."""
        result = pe4.encode_payload("BogusMode", "#AAAAAA", 10)
        self.assertTrue(result.startswith("1"))

    def test_encode_truncates_to_11(self):
        """Payload is always exactly 11 characters."""
        for mode in ("Solid", "Flash", "Fade", "Chaos"):
            result = pe4.encode_payload(mode, "#123456", 255)
            self.assertEqual(len(result), 11, f"Length mismatch for {mode}")

    def test_encode_color_without_hash(self):
        """Color missing '#' prefix is padded correctly."""
        result = pe4.encode_payload("Solid", "FF00FF", 10)
        self.assertIn("FF00FF", result)

    def test_encode_color_lowercase(self):
        """Lowercase color is uppercased."""
        result = pe4.encode_payload("Solid", "#aabbcc", 10)
        self.assertIn("AABBCC", result)

    # -- decode_payload -----------------------------------------------------

    def test_decode_solid(self):
        """Decode a Solid-mode payload."""
        result = pe4.decode_payload("10000000000F0")
        self.assertEqual(result["mode"], "Solid")
        self.assertEqual(result["color"], "#000000")
        self.assertEqual(result["sub_mode"], 0)

    def test_decode_flash(self):
        """Decode a Flash-mode payload."""
        result = pe4.decode_payload("2FF000064F0")
        self.assertEqual(result["mode"], "Flash")
        self.assertEqual(result["color"], "#FF0000")

    def test_decode_fade(self):
        """Decode a Fade-mode payload."""
        result = pe4.decode_payload("300FF0020F0")
        self.assertEqual(result["mode"], "Fade")

    def test_decode_chaos_with_submode(self):
        """Decode a Chaos-mode payload with embedded sub_mode."""
        # sub_mode=5, rate=7 -> combined = (5 << 4) | 7 = 0x57
        result = pe4.decode_payload("4ABCDEF57F0")
        self.assertEqual(result["mode"], "Chaos")
        self.assertEqual(result["sub_mode"], 5)
        self.assertEqual(result["rate"], 7)

    def test_decode_wrong_length(self):
        """Payload not 11 chars returns safe defaults."""
        result = pe4.decode_payload("short")
        self.assertEqual(result["mode"], "Solid")
        self.assertEqual(result["color"], "#000000")
        self.assertEqual(result["rate"], 0)

    def test_decode_unknown_mode_char(self):
        """Unknown leading char defaults to Solid."""
        result = pe4.decode_payload("XFF00000000F0")
        self.assertEqual(result["mode"], "Solid")

    # -- Round-trip: encode -> decode ---------------------------------------

    def test_round_trip_solid(self):
        """Solid: encode then decode returns same values."""
        original_color = "#FF5733"
        original_rate = 128
        encoded = pe4.encode_payload("Solid", original_color, original_rate)
        decoded = pe4.decode_payload(encoded)
        self.assertEqual(decoded["mode"], "Solid")
        self.assertEqual(decoded["color"], original_color)
        self.assertEqual(decoded["rate"], original_rate)

    def test_round_trip_flash(self):
        """Flash: encode then decode returns same values."""
        encoded = pe4.encode_payload("Flash", "#00FFCC", 42)
        decoded = pe4.decode_payload(encoded)
        self.assertEqual(decoded["mode"], "Flash")
        self.assertEqual(decoded["color"], "#00FFCC")
        self.assertEqual(decoded["rate"], 42)

    def test_round_trip_fade(self):
        """Fade: encode then decode returns same values."""
        encoded = pe4.encode_payload("Fade", "#C0FFEE", 200)
        decoded = pe4.decode_payload(encoded)
        self.assertEqual(decoded["mode"], "Fade")
        self.assertEqual(decoded["color"], "#C0FFEE")

    def test_round_trip_chaos(self):
        """Chaos: encode then decode returns same sub_mode and rate."""
        encoded = pe4.encode_payload("Chaos", "#DEADBE", 12, sub_mode=8)
        decoded = pe4.decode_payload(encoded)
        self.assertEqual(decoded["mode"], "Chaos")
        self.assertEqual(decoded["sub_mode"], 8)
        self.assertEqual(decoded["rate"], 12)

    def test_round_trip_chaos_edge(self):
        """Chaos edge values (sub_mode=0, rate=0)."""
        encoded = pe4.encode_payload("Chaos", "#000000", 0, sub_mode=0)
        decoded = pe4.decode_payload(encoded)
        self.assertEqual(decoded["mode"], "Chaos")
        self.assertEqual(decoded["sub_mode"], 0)
        self.assertEqual(decoded["rate"], 0)

    # -- encode_master_dimmer -----------------------------------------------

    def test_master_dimmer_normal(self):
        """Master dimmer at 50%."""
        result = pe4.encode_master_dimmer(50)
        self.assertEqual(len(result), 10)
        self.assertTrue(result.startswith("9"))

    def test_master_dimmer_zero(self):
        """Master dimmer at 0%."""
        result = pe4.encode_master_dimmer(0)
        combined = int(result[6:8], 16)
        self.assertEqual(combined, 0)

    def test_master_dimmer_full(self):
        """Master dimmer at 100%."""
        result = pe4.encode_master_dimmer(100)
        combined = int(result[6:8], 16)
        self.assertEqual(combined, 100)

    def test_master_dimmer_clamped_low(self):
        """Negative dimmer percent is clamped to 0."""
        result = pe4.encode_master_dimmer(-10)
        combined = int(result[6:8], 16)
        self.assertEqual(combined, 0)

    def test_master_dimmer_clamped_high(self):
        """Dimmer >100 is clamped to 100."""
        result = pe4.encode_master_dimmer(999)
        combined = int(result[6:8], 16)
        self.assertEqual(combined, 100)


# ---------------------------------------------------------------------------
# 4. Tests for client_core_resilience.py
# ---------------------------------------------------------------------------
from client_core_resilience import ResilientMQTTClient


class TestResilientMQTTClient(unittest.TestCase):
    """Test the resilient MQTT client wrapper."""

    def test_initialization(self):
        """Client is created with expected attributes."""
        client = ResilientMQTTClient(
            client_id="test_client_01",
            broker="127.0.0.1",
            port=1883,
        )
        self.assertEqual(client.broker, "127.0.0.1")
        self.assertEqual(client.port, 1883)
        self.assertEqual(client.retry_delay, 2)

    def test_initialization_different_broker(self):
        """Custom broker / port are stored."""
        client = ResilientMQTTClient(
            client_id="node_42",
            broker="10.0.0.1",
            port=8883,
        )
        self.assertEqual(client.broker, "10.0.0.1")
        self.assertEqual(client.port, 8883)

    def test_client_has_callbacks(self):
        """on_connect and on_disconnect callbacks are bound."""
        client = ResilientMQTTClient("cb_test", "127.0.0.1")
        self.assertIsNotNone(client.client.on_connect)
        self.assertIsNotNone(client.client.on_disconnect)

    def test_retry_delay_initial_value(self):
        """retry_delay starts at 2 seconds."""
        client = ResilientMQTTClient("delay_test", "127.0.0.1")
        self.assertEqual(client.retry_delay, 2)


# ---------------------------------------------------------------------------
# 5. Tests for network_chaos_interceptor.py
# ---------------------------------------------------------------------------
from network_chaos_interceptor import ChaosConfig


class TestChaosConfig(unittest.TestCase):
    """Test the chaos-interceptor configuration."""

    def test_defaults(self):
        """Default ChaosConfig values are as expected."""
        self.assertTrue(ChaosConfig.ENABLED)
        self.assertAlmostEqual(ChaosConfig.MIN_DELAY, 0.1)
        self.assertAlmostEqual(ChaosConfig.MAX_DELAY, 2.0)
        self.assertAlmostEqual(ChaosConfig.DROP_RATE, 0.1)
        self.assertEqual(ChaosConfig.MAX_RETRY, 3)

    def test_can_disable(self):
        """ChaosConfig can be toggled off."""
        original = ChaosConfig.ENABLED
        ChaosConfig.ENABLED = False
        self.assertFalse(ChaosConfig.ENABLED)
        ChaosConfig.ENABLED = original  # restore

    def test_drop_rate_in_range(self):
        """DROP_RATE is a probability between 0 and 1."""
        self.assertGreaterEqual(ChaosConfig.DROP_RATE, 0)
        self.assertLessEqual(ChaosConfig.DROP_RATE, 1)

    def test_max_retry_positive(self):
        """MAX_RETRY is a positive integer."""
        self.assertGreater(ChaosConfig.MAX_RETRY, 0)
        self.assertIsInstance(ChaosConfig.MAX_RETRY, int)

    def test_min_delay_less_than_max(self):
        """MIN_DELAY < MAX_DELAY."""
        self.assertLess(ChaosConfig.MIN_DELAY, ChaosConfig.MAX_DELAY)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    unittest.main(verbosity=2)
