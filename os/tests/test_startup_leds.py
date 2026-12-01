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

    def test_failure_codes_have_exact_flash_counts_and_a_dark_pause(self):
        for stage, count in leds.ERRORS.items():
            for flash in range(count):
                self.assertEqual(leds.frame(stage, flash * 0.4 + 0.1), (leds.RED,) * 12)
                self.assertEqual(leds.frame(stage, flash * 0.4 + 0.3), (leds.OFF,) * 12)
            self.assertEqual(leds.frame(stage, count * 0.4 + 0.5), (leds.OFF,) * 12)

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
