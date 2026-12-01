# Keybow AI OS: experimental build foundation

This directory is an unfinished development starting point for the original
12-key Keybow and Raspberry Pi Zero WH. It is **not a usable OS or SD-card
release**. Do not install it on your card. The existing Raspberry Pi OS Lite
implementation remains available in [pi/README.md](../pi/README.md).

The configuration starts from Buildroot 2025.02.9's Pi Zero W configuration
and selects ARM1176, a compressed RAM root filesystem, Python, Wi-Fi firmware
and WPA supplicant. A previous baseline compiled; the integration with the
application and startup is still being verified by GitHub Actions and has not
been booted on hardware. The candidate image includes the existing Pi bridge,
original-board Python library and GPIO/SPI dependencies. An experimental BusyBox
service mounts the boot partition read-only, imports credentials into RAM, and
starts Wi-Fi, DHCP and the bridge with bounded restart delays. It has not been
validated on a Pi. Startup LED diagnostics are included, with automated tests;
physical validation, complete release packaging,
licensing and hardware acceptance remain outstanding. See the
[OS plan](../docs/keybow-ai-os-plan.md) for the acceptance criteria.

## Developer build attempt

On a Linux machine with the [Buildroot host prerequisites](https://buildroot.org/downloads/manual/manual.html#requirement), Git, network access and adequate disk space:

```sh
./os/scripts/build.sh
```

This clones Buildroot tag `2025.02.9`, verifies the resolved commit
`a6758069c24166b757580af1ea30d3304d9fd5d1` and refuses a modified checkout.
The Buildroot checkout and output default to sibling directories outside the
repository. Set `BUILDROOT_DIR` and `OUTPUT_DIR` to choose different paths.
Existing checkouts must already be at the pinned commit. The script applies the
configuration on each invocation. Buildroot downloads further source archives;
network access and source availability are required. This is not yet a
reproducible release, even if the command succeeds.

The files under `boot/` are draft templates; the build does not currently
package or install them. Wi-Fi and pairing credentials must never be committed.
No SD card should be written until the complete image, installer and physical
acceptance tests are ready.

## GitHub build

The experimental GitHub Actions workflow builds this configuration on a Linux
runner and uploads Buildroot output if the build succeeds. The artifact is for
developers: it is not packaged for an SD card and does not contain a complete
Keybow AI OS. See [HARDWARE.md](HARDWARE.md) for the original switch and LED
mapping. Check the Actions run and logs before relying on any build output.

## Configuration importer (development)

The image includes `configure.py`, a tested parser for the proposed
`wifi.conf` and existing Pi pairing export. It creates a new mode-0600 file
for use in RAM and refuses to overwrite an existing output. The experimental boot service looks for `wifi.conf` and `pi-pairing.json` on
the boot partition. This has not been validated on a Pi or packaged into an
installable release. The Wi-Fi input format under development is:

```ini
[network]
ssid=YourNetwork
password=YourPassword
country=GB
```

It accepts one WPA2-Personal network with a printable ASCII passphrase of
8–63 characters (or a 64-digit hexadecimal PSK). The SSID is UTF-8, up to
32 bytes; country is an uppercase two-letter regulatory code. Configuration
files on FAT32 are plaintext, so keep the card and pairing export private.
Do not commit real credentials, paste them into build logs, or upload them as
GitHub artifacts.

## Startup LED diagnostics

The custom OS tests all 12 LEDs in red, green and blue, then walks a cyan
pixel through keys 0–11. This takes about 2.1 seconds after userspace reaches
the startup service. It tests LED output, not physical switch operation.
Before this point, firmware/kernel failures cannot be reported on the Keybow;
use the Pi activity LED or a development console.

After configuration import, the bridge initializes GPIO and SPI and shows
four purple keys. A blue chase on the first six keys means Wi-Fi association;
six steady blue keys plus a chase on the remaining six means DHCP is pending.
All-green for one second means WPA association **and** a usable IPv4 address.
Amber breathing means the desktop connection/state sync is pending. After an
authenticated connection and its first state message, existing app effects
take over. Diagnostic LEDs return on disconnect; stale approval arming is
cleared by the existing bridge logic. Fast desktop connections may go directly
to app effects. Only the current LED owner writes SPI: the supervisor closes
its SPI handle before starting/restarting the bridge, and resumes diagnostics
only after that process exits.

Failures repeat red flashes with a dark pause between groups:

| Flashes | Meaning |
| --- | --- |
| 1 | Read-only boot partition could not be mounted |
| 2 | Wi-Fi configuration missing or invalid |
| 3 | Pairing configuration missing or invalid |
| 4 | Wi-Fi driver/control interface unavailable |
| 5 | WPA supplicant reported authentication failure |
| 6 | Association has not completed after 30 seconds |
| 7 | Associated, but no usable IPv4 address after 30 seconds |
| 8 | No authenticated desktop state after 15 seconds of network readiness |
| 9 | Desktop authentication/protocol validation failed |
| 10 | Bridge exited or could not start; restart pending |

Association timeout alone cannot distinguish an absent AP from every kind of
authentication failure. Code 5 requires an explicit WPA failure event. A peer
that closes the socket without a protocol error may appear as code 8 rather
than 9. Diagnostics never print credentials, SSIDs or addresses. Network
status is sampled once per second from the local WPA control socket and IPv4
interface state, with bounded socket waits. Flashing does not pause retries;
boot mounts and failed child processes retry every ten seconds. Missing
configuration is checked again every ten seconds, although a read-only card
normally needs editing on a PC and rebooting. SPI failures are logged and
retried without blocking network startup; broken LED hardware cannot display
its own error. Hardware, timing and recovery still need physical Pi testing.
