# Keybow AI OS: experimental FAT32 boot package

This directory builds a custom OS for the original 12-key Keybow and Raspberry
Pi Zero W/WH. The FAT32 package is an **experimental hardware-test build**, not
a physically validated release. Use a spare card for initial testing. The
existing implementation remains available in [pi/README.md](../pi/README.md).

The configuration starts from Buildroot 2025.02.9's Pi Zero W configuration
and selects ARM1176, a compressed RAM root filesystem, Python, Wi-Fi firmware
and WPA supplicant. The application/startup image passed the GitHub build and
filesystem checks; it has not been booted on hardware. The image includes the existing Pi bridge,
original-board Python library and GPIO/SPI dependencies. An experimental BusyBox
service mounts the boot partition read-only, imports credentials into RAM, and
starts Wi-Fi, DHCP and the bridge with bounded restart delays. It has not been
validated on a Pi. Startup LED diagnostics are included, with automated tests;
physical validation and hardware acceptance remain outstanding. CI now
assembles a flat FAT32 ZIP with checksums, notices and a separate source
collection. This packaging update still needs its first complete CI build. See the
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

The files under `boot/` supply the packaged configuration and setup guide.
Wi-Fi and pairing credentials must never be committed. `rdinit=/init` uses
Buildroot's initramfs wrapper to mount devtmpfs before BusyBox init; the service
explicitly loads the modular Wi-Fi and SPI drivers before starting Python.
The kernel retains the BCM2835 chip's zero-based GPIO range for the original
RPi.GPIO event adapter; CI verifies that compatibility after compilation.
See [HARDWARE.md](HARDWARE.md) for the reason and physical validation status.
WPA is built with nl80211 and its Unix control interface: the importer emits
`ctrl_interface=...` and the diagnostic probe uses that socket. Without this
feature the WPA parser rejects the generated setting and exits during startup.
CI checks the resolved Buildroot options, compiled WPA configuration and
installed binary parser before packaging.

## GitHub build

### W4 bridge update (2026-12-07)

The OS build includes the Windows Workspace W4 bridge capability
`approval_keys_v2`. A W4 desktop can select fixed approval keys 7 (approve once)
and 8 (decline), with fresh device-side press tokens and matching review LEDs.
Older desktops retain the original 0/1/2 approval mapping automatically. Keys
held before a review is armed, queued old edges and mapping changes cannot gain
a new approval token.

This update keeps the existing GPIO compatibility patch, WPA control interface,
startup LEDs, bounded failure reports, boot configuration and pairing format.
The build contains no real Wi-Fi or pairing settings. Retain a copy of your
working card and its private `wifi.conf` and `pi-pairing.json` when testing the
new FAT32 package; do not upload those settings to GitHub. W4 hardware acceptance
is still pending and must be checked separately from the automated build.

### W5 LEDs and Music update (2026-12-07)

This build additionally advertises `workspace_leds_v2`. With the W5 desktop,
each conversation slot shows its own live state: idle neutral, working blue,
review amber, unread completion green and error red. Hold Music (2) for the
green Spotify controls; release restores current task statuses. The Windows
desktop owns all media/AI routing; the Pi only sends authenticated key edges
and renders bounded display state. It receives no prompts or chat identities.
Old desktops continue to use the legacy effects. Disconnect or Debug clears
Workspace display state. The existing GPIO/WPA/startup diagnostics and private
configuration formats are preserved; physical acceptance remains pending.

### Build outputs

The experimental GitHub Actions workflow runs the tests, builds the ARMv6
system, checks the rootfs, collects Buildroot legal-info, and packages the boot
files. Its outputs are:

- `keybow-ai-os-experimental-fat32`: contains `keybow-ai-os.zip` and its SHA-256
  checksum. Unpack the artifact download first; then extract the inner boot ZIP
  directly to a spare card's first FAT32 primary partition (MBR).
- `keybow-os-legal-info`: license manifests/notices, collected package sources,
  the exact application source and Buildroot recipes. Retain this with the
  binary package; review Buildroot's collection README before redistribution.
- `experimental-keybow-buildroot-output-not-an-sd-release`: raw development
  output for diagnosing failures; this is not the FAT32 package.

The packager whitelists boot firmware, the ARM zImage, the Pi Zero W DTB and
the compressed rootfs, and puts those files at ZIP root. It checks the init
wrapper, startup module loading, DHCP script, Python hardware modules, wireless
drivers/firmware and firmware symlink targets. Unrelated image files and real
settings are excluded. `VERSION.json` records source revisions; `SHA256SUMS`
covers every packaged file except itself. Matching input bytes/revision/epoch
produce matching ZIP bytes with the same Python/zlib environment. This does
not establish reproducibility of the Buildroot compilation itself.

To package an existing successful build after collecting legal-info:

```sh
./os/scripts/build.sh legal-info
python3 os/scripts/package.py --images ../keybow-build-output/images \
  --legal-info ../keybow-build-output/legal-info --output ../keybow-release \
  --revision "$(git rev-parse HEAD)" --epoch "$(git show -s --format=%ct HEAD)"
python3 os/scripts/package.py --verify ../keybow-release/keybow-ai-os.zip
```

The ZIP includes `README.txt` with setup and LED instructions. Copy
`wifi.conf.example` to `wifi.conf`, edit it, and add the Windows pairing export
as `pi-pairing.json`; neither real settings file is shipped. No separate OS
installation is required. See [HARDWARE.md](HARDWARE.md) for the switch/LED
mapping. A successful package check does not prove that the Pi boots.

## Configuration importer (development)

The image includes `configure.py`, a tested parser for the proposed
`wifi.conf` and existing Pi pairing export. It creates a new mode-0600 file
for use in RAM and refuses to overwrite an existing output. The experimental boot service looks for `wifi.conf` and `pi-pairing.json` on
the boot partition. This has not been validated on a Pi. The Wi-Fi format is:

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

Error N steadily lights the first N keys red; the remaining keys stay off.
Keys fill from bottom-left, left to right across each row, then upwards
(logical keys 0–11). Count lit keys instead of flashes. For example, eight
red keys mean code 8. The display updates when the error changes or clears.

| Red keys | Meaning |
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
interface state, with bounded socket waits. The steady display does not pause retries;
boot mounts and failed child processes retry every ten seconds. Missing
configuration is checked again every ten seconds, although a read-only card
normally needs editing on a PC and rebooting. SPI failures are logged and
retried without blocking network startup; broken LED hardware cannot display
its own error. Hardware, timing and recovery still need physical Pi testing.

## SD-card failure report

On a failure, `KEYBOW-LOG.json` is written at the FAT32 root so the card can be
inspected on Windows. Allow at least 60 seconds after an error before powering
off and reinserting the card. The report contains build revision, kernel,
boot ID, uptime, recent startup/network stages, child exit codes and classified
exceptions with stack locations. The wrapper also catches import failures
before the bridge main loop starts. It never saves raw stderr/exception text,
source lines, locals, credentials, SSIDs or network addresses.

At most 32 events and 64 KiB are retained. The first failure is exported
promptly; subsequent changed snapshots are throttled to once per minute.
The supervisor briefly remounts the boot partition writable, writes and
fsyncs a temporary report, replaces the old report and restores read-only
mounting in a finally block. Failed restoration is retried before further
exports. Read-only cards or logging errors do not stop child supervision.
No power-loss guarantee applies during these writes.

A healthy boot preserves the last report. Create `disable-sd-logging` on the
card to disable persistent writes. Errors before userspace or before the boot
partition can be mounted cannot be recorded there. The OS still uses RAM for
normal service state and never writes credentials back to the card.
