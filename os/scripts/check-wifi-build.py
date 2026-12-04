"""Verify compiled WPA supports the configuration and API used by Keybow."""
from pathlib import Path
import sys


def check(output):
    config = (output / '.config').read_text().splitlines()
    for option in ('BR2_PACKAGE_WPA_SUPPLICANT_NL80211=y',
                   'BR2_PACKAGE_WPA_SUPPLICANT_CTRL_IFACE=y'):
        if option not in config:
            raise ValueError('Missing Buildroot option: ' + option)
    configs = list((output / 'build').glob('wpa_supplicant-*/wpa_supplicant/.config'))
    if len(configs) != 1:
        raise ValueError('Expected one compiled WPA configuration')
    compiled = configs[0].read_text().splitlines()
    if 'CONFIG_DRIVER_NL80211=y' not in compiled:
        raise ValueError('Compiled WPA is missing nl80211')
    if not {'CONFIG_CTRL_IFACE=y', 'CONFIG_CTRL_IFACE=unix'} & set(compiled):
        raise ValueError('Compiled WPA is missing the Unix control interface')
    # no_ctrl_interface is a global parser field compiled under CONFIG_CTRL_IFACE.
    binary = (output / 'target/usr/sbin/wpa_supplicant').read_bytes()
    if b'no_ctrl_interface\0' not in binary:
        raise ValueError('Installed WPA binary lacks the control-interface parser')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: check-wifi-build.py BUILDROOT_OUTPUT_DIRECTORY')
    try:
        check(Path(sys.argv[1]))
    except (OSError, ValueError) as exc:
        raise SystemExit('Wi-Fi build validation failed: ' + str(exc))
    print('WPA nl80211 and control-interface configuration and binary verified')
