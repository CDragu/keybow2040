"""Deterministic userspace LED diagnostics with no physical Pi required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import startup_leds as leds
from pi.bridge import PiBridge
from pi.service import MockHardware
from pi.tests.test_bridge import FakeClient, Clock


class DiagnosticTests(unittest.TestCase):
    def test_self_test_covers_rgb_and_every_logical_led(self):
        for age, color in ((0.1, leds.RED), (0.4, leds.GREEN), (0.7, leds.BLUE)):
            self.assertEqual(leds.self_test_frame(age), (color,) * 12)
        for index in range(12):
            pixels = leds.self_test_frame(0.95 + index * 0.1)
            self.assertEqual([i for i, c in enumerate(pixels) if c != leds.OFF], [index])
        self.assertIsNone(leds.self_test_frame(2.2))

    def test_failure_codes_light_exactly_the_code_count_without_flashing(self):
        for stage, count in leds.ERRORS.items():
            expected = (leds.RED,) * count + (leds.OFF,) * (12 - count)
            for now in (0, 0.1, 0.3, 1.6, 4.1, 30, 1234.5):
                with self.subTest(stage=stage, now=now):
                    self.assertEqual(leds.frame(stage, now), expected)

    def test_changing_error_clears_surplus_keys_and_recovery_replaces_red(self):
        hardware = MockHardware()
        for stage, now in (('bridge', 0), ('wifi_config', 1), ('online', 2)):
            for index, color in enumerate(leds.frame(stage, now)):
                hardware.set_led(index, color)
            hardware.show()
        self.assertEqual(hardware.frames[0], (leds.RED,) * 10 + (leds.OFF,) * 2)
        self.assertEqual(hardware.frames[1], (leds.RED,) * 2 + (leds.OFF,) * 10)
        self.assertEqual(hardware.frames[2], (leds.GREEN,) * 12)

    def test_spi_wire_order_matches_original_hardware(self):
        calls = []
        class Spi:
            def open(self, bus, device):
                calls.append((bus, device))
            def xfer2(self, data):
                calls.append(data)
            def close(self):
                calls.append('closed')
        import types
        with patch.dict(sys.modules, {'spidev': types.SimpleNamespace(SpiDev=Spi)}):
            device = leds.SpiPixels()
            pixels = [(i, 0, 0) for i in range(12)]
            device.show(pixels)
            device.close()
        wire = calls[1]
        for logical, physical in enumerate((3, 7, 11, 2, 6, 10, 1, 5, 9, 0, 4, 8)):
            self.assertEqual(wire[8 + physical * 4:12 + physical * 4],
                             [255, 0, 0, logical])
        self.assertEqual(calls[-1], 'closed')
        self.assertEqual(len(calls), 3)  # Handoff does not clear another owner's frame.

    def test_spi_failure_is_retried_without_stopping_startup(self):
        attempts = []
        def broken():
            attempts.append(1)
            raise OSError('no SPI')
        display = leds.Display(broken)
        display.show('starting', 0)
        display.show('boot', 1)
        self.assertEqual(len(attempts), 1)
        display.show('boot', 10)
        self.assertEqual(len(attempts), 2)

    def test_network_timeouts_and_recovery_are_distinct(self):
        state = ['associating']
        network = leds.NetworkStatus(lambda: state[0])
        self.assertEqual(network.stage(0), 'associating')
        self.assertEqual(network.stage(30), 'association_timeout')
        state[0] = 'dhcp'
        self.assertEqual(network.stage(31), 'dhcp')
        self.assertEqual(network.stage(61), 'dhcp_timeout')
        state[0] = 'online'
        self.assertEqual(network.stage(62), 'online')

    def test_wifi_success_requires_association_and_usable_ip(self):
        with tempfile.TemporaryDirectory() as tmp:
            probe = leds.WifiProbe(Path(tmp))
            self.assertEqual(probe(), 'wifi_config')
            (Path(tmp) / 'wpa.conf').touch()
            with patch.object(probe, '_status', return_value={'wpa_state': 'COMPLETED'}), \
                 patch.object(probe, 'has_address', return_value=False):
                self.assertEqual(probe(), 'dhcp')
            with patch.object(probe, '_status', return_value={'wpa_state': 'COMPLETED'}), \
                 patch.object(probe, 'has_address', return_value=True):
                self.assertEqual(probe(), 'online')
            probe._event(b'<3>CTRL-EVENT-SSID-TEMP-DISABLED reason=WRONG_KEY')
            with patch.object(probe, '_status', return_value={'wpa_state': 'SCANNING'}):
                self.assertEqual(probe(), 'wifi_auth')
            probe._event(b'<3>CTRL-EVENT-CONNECTED')
            with patch.object(probe, '_status', return_value={'wpa_state': 'SCANNING'}):
                self.assertEqual(probe(), 'associating')
            probe.close()

    def test_bridge_waits_for_initial_state_and_restores_diagnostics_on_disconnect(self):
        clock, client, hw = Clock(), FakeClient(), MockHardware()
        status = leds.BridgeStatus(leds.NetworkStatus(lambda: 'online'))
        bridge = PiBridge(hw, client, clock, startup_status=status)
        client.events.put(('connected', 1))
        bridge.tick()
        self.assertEqual(tuple(hw.leds), leds.frame('hardware', clock()))
        clock.advance(0.5)
        bridge.tick()
        self.assertEqual(tuple(hw.leds), (leds.GREEN,) * 12)
        clock.advance(2)
        bridge.tick()
        self.assertFalse(bridge.state_synced)
        self.assertIsNone(bridge.arm)
        client.events.put(('state', 1, {'phase': 'idle', 'arm': None, 'cue': None, 'cue_id': 1}))
        bridge.tick()
        self.assertTrue(bridge.state_synced)
        self.assertEqual(tuple(hw.leds), tuple(bridge.effects.frame(clock())))
        client.events.put(('disconnected', 1))
        bridge.tick()
        self.assertFalse(bridge.state_synced)
        self.assertIsNone(bridge.arm)
        self.assertNotEqual(tuple(hw.leds), tuple(bridge.effects.frame(clock())))
        bridge.close()

    def test_desktop_auth_error_and_unreachable_have_different_codes(self):
        status = leds.BridgeStatus(leds.NetworkStatus(lambda: 'online'))
        status.frame(0, False)
        status.frame(0.5, False)
        self.assertEqual(status.frame(20.1, False, 'auth'), leds.frame('desktop_auth', 20.1))
        self.assertEqual(status.frame(20.1, False, 'unreachable'), leds.frame('desktop', 20.1))
        self.assertIsNone(status.frame(20.1, True))


if __name__ == '__main__':
    unittest.main()
