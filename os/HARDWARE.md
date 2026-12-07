# Original Keybow hardware reference

This describes the original 12-key board, not Keybow 2040. Pimoroni's
[original firmware source](https://github.com/pimoroni/keybow-firmware/blob/35d3f08c77e5fe6fa39ef4851144b68059e7f682/keybow/keybow.c)
configures each switch as an independent GPIO input with a pull-up. A low
level means pressed. Its loop compares each input with its previous state,
delivers transitions to Lua and sleeps about 1 ms per loop. The original
also produces USB HID events; the new OS is planned to send key events to
the desktop over the existing authenticated connection instead. HID remains
optional and is not enabled by this work.

The existing [Pi hardware adapter](../pi/service.py) wraps Pimoroni's
[keybow-python](https://github.com/pimoroni/keybow-python/blob/5024a024444eb6351fdc4bae82b08657afe1fdf7/library/keybow/__init__.py).
Its GPIO and LED mapping agrees with the original firmware. The Python library
uses GPIO edge callbacks with debounce rather than the original polling loop.

| Logical key | BCM GPIO | APA102 chain index |
| --- | --- | --- |
| 0 | 17 | 3 |
| 1 | 27 | 7 |
| 2 | 23 | 11 |
| 3 | 22 | 2 |
| 4 | 24 | 6 |
| 5 | 5 | 10 |
| 6 | 6 | 1 |
| 7 | 12 | 5 |
| 8 | 13 | 9 |
| 9 | 20 | 0 |
| 10 | 16 | 4 |
| 11 | 26 | 8 |

The original firmware clocks the APA102 LED chain through SPI0 and sends
colour bytes in blue, green, red order. The Python library provides the LED
framing and logical-to-chain mapping. The OS must package that library and
its GPIO/SPI dependencies before the existing adapter can run on the Pi.
These details have been checked against source code, not physical hardware.

## Kernel GPIO compatibility

The pinned kernel dynamically numbers the BCM2835 GPIO chip. The packaged
RPi.GPIO 0.7.1 event code exports BCM pin numbers directly through GPIO sysfs,
which requires the legacy zero-based range. This is a known incompatibility
with the newer kernel ([upstream report](https://github.com/raspberrypi/linux/issues/6037)).
It is a likely cause of the observed code-10 bridge startup failure; the
actual device traceback has not been captured.

The dedicated Pi Zero W/WH build applies the patch under `os/patches/linux/`
to retain base 0 for the BCM2835 chip. It leaves the BCM2711 chip unchanged.
CI checks the patched kernel source and enabled GPIO sysfs interface after
compilation, in addition to the rootfs hardware module checks. This preserves
the original callback/debounce path and approval-edge timing. It is a
compatibility measure for this fixed hardware/library combination; a future
character-device GPIO adapter should remove that dependency.

Bridge stderr now reaches the development console, and a launcher captures
structured exceptions even before bridge imports complete. The supervisor
exports a bounded `KEYBOW-LOG.json` failure snapshot on the SD card, including
exit codes and stack locations while omitting raw messages and configuration.
The boot partition is briefly writable for that snapshot and otherwise
read-only. A successful build does not confirm the physical startup fix.
