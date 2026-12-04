"""Check that the board compatibility patch changes only the BCM2835 base."""
from pathlib import Path
import importlib.util
import subprocess
import tempfile
import unittest

OS = Path(__file__).resolve().parents[1]
PATCH = OS / 'patches/linux/0001-keybow-preserve-bcm2835-sysfs-gpio-numbering.patch'
spec = importlib.util.spec_from_file_location('kernel_gpio_check', OS / 'scripts/check-kernel-gpio.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class GpioCompatibilityTests(unittest.TestCase):
    def test_built_kernel_check_rejects_dynamic_numbering_and_missing_sysfs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / '.config'
            source = root / 'drivers/pinctrl/bcm/pinctrl-bcm2835.c'
            source.parent.mkdir(parents=True)
            config.write_text('CONFIG_GPIO_SYSFS=y\n')
            source.write_text('static const struct gpio_chip bcm2835_gpio_chip = { .base = -1, };')
            with self.assertRaisesRegex(ValueError, 'base 0'):
                checker.check(root)
            source.write_text('static const struct gpio_chip bcm2835_gpio_chip = { .base = 0, };')
            checker.check(root)
            config.write_text('# CONFIG_GPIO_SYSFS is not set\n')
            with self.assertRaisesRegex(ValueError, 'sysfs'):
                checker.check(root)

    def test_patch_restores_legacy_bcm_numbering_without_changing_bcm2711(self):
        source = '''static const struct gpio_chip bcm2835_gpio_chip = {
\t.get = bcm2835_gpio_get,
\t.set = bcm2835_gpio_set,
\t.set_config = gpiochip_generic_config,
\t.base = -1,
\t.ngpio = BCM2835_NUM_GPIOS,
\t.can_sleep = false,
\t.add_pin_ranges = bcm2835_add_pin_ranges_fallback,
};

static const struct gpio_chip bcm2711_gpio_chip = {
\t.base = -1,
};
'''
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'drivers/pinctrl/bcm/pinctrl-bcm2835.c'
            target.parent.mkdir(parents=True)
            target.write_bytes(source.encode())
            result = subprocess.run(['git', 'apply', str(PATCH)],
                                    cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            changed = target.read_text()
            bcm2835, bcm2711 = changed.split('static const struct gpio_chip bcm2711_gpio_chip')
            self.assertIn('.base = 0,', bcm2835)
            self.assertIn('.base = -1,', bcm2711)
            # A second application must fail rather than silently patch another chip.
            second = subprocess.run(['git', 'apply', str(PATCH)],
                                    cwd=directory, capture_output=True, text=True)
            self.assertNotEqual(second.returncode, 0)


if __name__ == '__main__':
    unittest.main()
