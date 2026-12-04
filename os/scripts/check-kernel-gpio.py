"""Verify the built kernel retains the legacy GPIO API used by this Keybow."""
from pathlib import Path
import re
import sys


def check(kernel):
    config = (kernel / '.config').read_text()
    if 'CONFIG_GPIO_SYSFS=y' not in config.splitlines():
        raise ValueError('Kernel is missing the legacy GPIO sysfs interface')
    source = (kernel / 'drivers/pinctrl/bcm/pinctrl-bcm2835.c').read_text()
    chip = re.search(r'static const struct gpio_chip bcm2835_gpio_chip\s*=\s*\{(.*?)\};',
                     source, re.S)
    if not chip or not re.search(r'\.base\s*=\s*0\s*,', chip.group(1)):
        raise ValueError('BCM2835 must use GPIO base 0 for RPi.GPIO 0.7.1 events')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: check-kernel-gpio.py BUILT_KERNEL_DIRECTORY')
    try:
        check(Path(sys.argv[1]))
    except (OSError, ValueError) as exc:
        raise SystemExit('Kernel GPIO validation failed: ' + str(exc))
    print('Built kernel GPIO sysfs and BCM2835 numbering verified')
