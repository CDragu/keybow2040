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
validated on a Pi. Detailed boot/failure LEDs, complete release packaging,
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
