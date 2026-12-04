import importlib.util
import pathlib
import tempfile
import unittest

path = pathlib.Path(__file__).resolve().parents[1] / 'runtime/configure.py'
spec = importlib.util.spec_from_file_location('configure', path)
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)


class ConfigTests(unittest.TestCase):
    def test_escapes_password_and_encodes_ssid(self):
        output = config.wifi_config('[network]\nssid=home%1\npassword=ab"c\\def\ncountry=GB\n')
        self.assertIn('ssid=686f6d652531', output)
        self.assertIn('psk="ab\\"c\\\\def"', output)
        self.assertNotIn('ssid=home', output)

    def test_bad_wifi_is_rejected_without_exposing_password(self):
        for text in ('[network]\nssid=x\npassword=secret\ncountry=GB\n',
                     '[network]\nssid=x\npassword=abcdefgh\ncountry=GB\nfoo=bar\n',
                     '[network]\nssid=x\npassword=abcdefgh\ncountry=gb\n',
                     '[network]\nssid=x\npassword=abcdefgh\ncountry=GB\nssid=y\n',
                     '[network]\nssid=x\npassword=abcdefgh\ncountry=GB\n evil=1\n'):
            with self.subTest(text=text):
                with self.assertRaises(config.ConfigError) as caught:
                    config.wifi_config(text)
                self.assertNotIn('abcdefgh', str(caught.exception))

    def test_pairing_validation(self):
        valid = '{"host":"192.168.1.5","port":8765,"key":"' + 'ab'*32 + '"}'
        self.assertIn('192.168.1.5', config.pairing_config(valid))
        for bad in ('{}', valid.replace('8765', 'true'), valid.replace('192.168.1.5', 'bad\\nhost')):
            with self.assertRaises(config.ConfigError):
                config.pairing_config(bad)

    def test_runtime_file_private_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / 'private'
            config.write_private(p, 'hello')
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                config.write_private(p, 'oops')
            self.assertEqual(p.read_text(), 'hello')
