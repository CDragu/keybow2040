"""Reject the exact compiled-feature mismatch observed on the physical Pi."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

OS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('wifi_build_check', OS / 'scripts/check-wifi-build.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class WifiBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name)
        self.config = self.output / '.config'
        self.config.write_text('BR2_PACKAGE_WPA_SUPPLICANT_NL80211=y\n'
                               'BR2_PACKAGE_WPA_SUPPLICANT_CTRL_IFACE=y\n')
        self.compiled = self.output / 'build/wpa_supplicant-2.11/wpa_supplicant/.config'
        self.compiled.parent.mkdir(parents=True)
        self.compiled.write_text('CONFIG_DRIVER_NL80211=y\nCONFIG_CTRL_IFACE=y\n')
        self.binary = self.output / 'target/usr/sbin/wpa_supplicant'
        self.binary.parent.mkdir(parents=True)
        self.binary.write_bytes(b'\x7fELF\0no_ctrl_interface\0')

    def test_accepts_control_interface_in_source_config_and_installed_binary(self):
        checker.check(self.output)
        self.compiled.write_text('CONFIG_DRIVER_NL80211=y\nCONFIG_CTRL_IFACE=unix\n')
        checker.check(self.output)

    def test_rejects_disabled_control_interface_in_buildroot_or_compiled_wpa(self):
        for path in (self.config, self.compiled):
            original = path.read_text()
            path.write_text('\n'.join(line for line in original.splitlines() if 'CTRL_IFACE' not in line))
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    checker.check(self.output)
            path.write_text(original)

    def test_rejects_old_binary_even_when_configuration_has_been_changed(self):
        self.binary.write_bytes(b'\x7fELFctrl_interface error text without parser')
        with self.assertRaisesRegex(ValueError, 'binary'):
            checker.check(self.output)

    def test_rejects_compiled_driver_without_nl80211(self):
        self.compiled.write_text('CONFIG_CTRL_IFACE=y\n')
        with self.assertRaisesRegex(ValueError, 'nl80211'):
            checker.check(self.output)


if __name__ == '__main__':
    unittest.main()
