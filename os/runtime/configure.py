#!/usr/bin/env python3
"""Validate SD configuration and create private runtime files in RAM."""
import configparser
import json
import os
from pathlib import Path
import re
import sys

MAX_FILE = 16384


class ConfigError(ValueError):
    pass


def read_bounded(path):
    try:
        with open(path, 'rb') as f:
            data = f.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ConfigError('configuration too large')
        return data.decode('utf-8')
    except (OSError, UnicodeError):
        raise ConfigError('configuration unavailable or not UTF-8') from None


def wifi_config(text):
    parser = configparser.ConfigParser(interpolation=None, strict=True,
                                       empty_lines_in_values=False)
    try:
        parser.read_string(text)
        if parser.sections() != ['network'] or parser.defaults():
            raise ConfigError('expected one network section')
        network = parser['network']
        if set(network) != {'ssid', 'password', 'country'}:
            raise ConfigError('network must contain ssid, password and country')
        ssid = network['ssid'].encode('utf-8')
        password = network['password']
        country = network['country']
    except (configparser.Error, UnicodeError, KeyError):
        raise ConfigError('invalid network configuration') from None
    if not 1 <= len(ssid) <= 32 or any(x < 32 or x == 127 for x in ssid):
        raise ConfigError('invalid SSID')
    if not re.fullmatch('[A-Z]{2}', country):
        raise ConfigError('invalid country')
    if re.fullmatch('[0-9a-fA-F]{64}', password):
        psk = password.lower()
    elif 8 <= len(password) <= 63 and all(32 <= ord(c) <= 126 for c in password):
        psk = '"' + password.replace('\\', '\\\\').replace('"', '\\"') + '"'
    else:
        raise ConfigError('invalid WPA2 password')
    return ('country=' + country + '\nctrl_interface=/run/wpa_supplicant\n'
            'update_config=0\nnetwork={\n    ssid=' + ssid.hex() +
            '\n    psk=' + psk + '\n    key_mgmt=WPA-PSK\n}\n')


def pairing_config(text):
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        raise ConfigError('invalid pairing configuration') from None
    if not isinstance(data, dict):
        raise ConfigError('invalid pairing configuration')
    host, port, key = data.get('host'), data.get('port'), data.get('key')
    if (not isinstance(host, str) or not host.strip() or len(host) > 253 or
            any(ord(c) < 33 or ord(c) > 126 for c in host) or
            type(port) is not int or not 1 <= port <= 65535 or
            not isinstance(key, str) or not re.fullmatch('[a-fA-F0-9]{64}', key)):
        raise ConfigError('invalid pairing configuration')
    return json.dumps({'host': host, 'port': port, 'key': key}) + '\n'


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)


def main(argv):
    if len(argv) != 4 or argv[1] not in ('wifi', 'pairing'):
        print('Usage: configure.py wifi|pairing INPUT OUTPUT', file=sys.stderr)
        return 2
    try:
        text = read_bounded(argv[2])
        output = wifi_config(text) if argv[1] == 'wifi' else pairing_config(text)
        write_private(argv[3], output)
    except (ConfigError, OSError) as exc:
        print('Configuration error: ' + (str(exc) if isinstance(exc, ConfigError)
                                         else 'cannot write runtime file'), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
