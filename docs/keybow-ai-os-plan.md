# Keybow AI OS — minimal Wi-Fi-enabled firmware design

**Status:** Experimental implementation; the custom OS builds with startup LEDs,
Wi-Fi and bridge support. FAT32 packaging is implemented for CI verification;
physical boot and hardware acceptance are pending.
**Date:** 2026-12-01  
**Target:** Original Pimoroni 12-key Keybow with Raspberry Pi Zero WH (ARMv6, 32-bit), not the 16-key RP2040 Keybow 2040.

## 1. Motivation and goals

The original Keybow firmware booted a small Linux system from a FAT-formatted SD card without a separate Raspberry Pi OS installation. The present Pi implementation uses Raspberry Pi OS Lite, Python, systemd and manual installation, and troubleshooting Wi-Fi and SSH has made initial setup difficult.

Build a purpose-built **Keybow AI OS** that retains Wi-Fi and the convenience of the original firmware:

- Format a microSD card as FAT32, extract a release ZIP, supply Wi-Fi and pairing configuration, and boot.
- No Raspberry Pi Imager, manual package installation, terminal commands or SSH required for normal setup.
- Visible RGB progress from hardware initialization through Wi-Fi, DHCP and authenticated desktop connection.
- Run the OS from RAM, with the boot partition mounted read-only in normal operation; tolerate ordinary USB power removal.
- Reuse the existing Windows desktop, Codex, Spotify, key event and RGB logic; keep AI processing on the PC.
- Recover automatically from unavailable networks, desktop restarts and service crashes.
- Optionally provide standard USB HID keyboard operation when offline, without bypassing Codex approval safeguards.
- Keep the existing Pi OS Lite implementation and RP2040 firmware intact until the new path is validated.

This is not a new kernel or bare-metal operating system. Use **Buildroot** to produce a small Linux kernel, initramfs and preinstalled dependencies.

## 2. Architecture

```mermaid
flowchart TD
    W["Windows Keybow Codex desktop<br/>Codex CLI, Spotify, UI, approval policy"]
    N["Existing authenticated TCP protocol<br/>over private Wi-Fi LAN"]
    P["Pi bridge: key events, held-key state, RGB effects"]
    B["Boot/status supervisor and reconnect logic"]
    H["Optional USB HID gadget<br/>ordinary local macro keys"]
    O["Linux kernel + BusyBox + RAM root filesystem"]
    K["12 independent GPIO switches"]
    L["12 APA102 SPI RGB LEDs"]
    W <-->|Wi-Fi| N
    N <--> P
    B --> P
    P <--> K
    P --> L
    B --> O
    P --> O
    K -.-> H
    H -.->|USB, optional| W
```

Wi-Fi remains the primary bidirectional transport. The Pi initiates the connection to the Windows listener. USB supplies power and may optionally provide HID, but is not a prerequisite for network pairing. The Pi does not execute Codex, handle prompts, make approval decisions or hold Codex credentials.

### Existing integration points

- [Pi diagnostic and hardware guide](../pi/README.md): 12 switches, GPIO edge events and APA102 SPI LEDs; existing real and mock backends.
- [Pi bridge](../pi/bridge.py): retain the existing bridge behavior and hardware abstractions.
- [Pairing and RGB protocol](keybow-pairing.md): authenticated TCP, default port 8765, shared secret, reconnect behavior and existing effects.
- [Windows desktop guide](../desktop/README.md): virtual keypad, simulator, real Codex, Spotify and Windows installer.
- [Windows app plan](windows-app-plan.md): existing milestones and application scope.
- Shared networking code in `keybow_net/`; existing tests in `pi/tests/`, `keybow_net/tests/` and `desktop/tests/`.

Do not change protocol semantics merely to support a different boot environment. Prefer porting the current Python application and its dependencies to Buildroot before considering any smaller native replacement. The current legacy Keybow Lua OS is a reference, not a drop-in runtime for the existing Python bridge.

## 3. OS components

| Component | Purpose / decision |
| --- | --- |
| Linux kernel and Raspberry Pi boot firmware | Pi Zero WH / BCM2835 support; ARMv6 userspace, not ARMv7-only or AArch64 |
| BusyBox + init | Minimal userspace, startup scripts, supervision, DHCP and logging |
| Initramfs | Compressed root filesystem loaded from FAT32 and unpacked into RAM |
| GPIO and SPI drivers | Existing switch mapping, edge detection and APA102 LED output |
| brcmfmac + board Wi-Fi firmware/NVRAM | Onboard wireless; verify matching firmware and regulatory data |
| wpa_supplicant | WPA2-Personal baseline, explicit regulatory country, reconnect |
| udhcpc (or equivalent) | Acquire/renew IP address and routes |
| Python runtime and bridge dependencies | Reuse existing bridge, effects and authenticated protocol |
| mDNS (e.g. Avahi) | Optional hostname discovery, e.g. keybow-ai.local; not a substitute for desktop pairing |
| USB gadget HID | Optional standalone keyboard, separate milestone |
| Dropbear | Optional development-only SSH with key authentication; disabled in normal releases |
| Watchdog / supervisor | Recover from service failure; rate-limit retries |

Omit desktop environments, package managers, Bluetooth unless required, and unrelated background services. Include required licenses and notices, and pin the Buildroot, kernel, firmware and application source versions. Verify that Python, GPIO/SPI dependencies and Wi-Fi packages actually support ARMv6; do not assume existing wheels for newer Pi models work.

## 4. Installation and release layout

Example of the extracted ZIP on a single FAT32 microSD boot partition:

```text
/
├── bootcode.bin
├── start.elf
├── fixup.dat
├── kernel.img
├── rootfs.cpio.gz
├── config.txt
├── cmdline.txt
├── bcm2708-rpi-zero-w.dtb
├── overlays/
├── wifi.conf
├── keybow.json
├── pi-pairing.json        # user-supplied, NOT shipped with secrets
├── README.txt
└── LICENSES/
```

Names are proposed; confirm the kernel, DTB and firmware names against the selected Pi Zero W Buildroot configuration. Include any additional firmware files, overlays and device trees required by that build. Configure `config.txt` to load the initramfs and enable SPI; validate the kernel command line and init path. The released archive must boot directly after extraction, rather than requiring users to write a disk image.

Example `wifi.conf` (placeholder values only):

```ini
[network]
ssid=YourWiFiName
password=YourWiFiPassword
country=GB
```

Example `keybow.json`:

```json
{
  "hostname": "keybow-ai",
  "usb_hid_enabled": false,
  "ssh_enabled": false,
  "diagnostics": "ram"
}
```

Use a strict parser; never source a user-editable configuration file as shell code. Validate lengths, quoting, regulatory country and malformed input without logging secrets. Start with one WPA2-Personal network; test hidden SSIDs and additional authentication types separately. Original Pi Zero W supports 2.4 GHz Wi-Fi; 5 GHz-only networks are not supported by its onboard radio.

### First boot for the user

1. Back up the existing card and format a spare microSD card as FAT32 (not exFAT).
2. Extract the released `keybow-ai-os.zip` to the root of the card.
3. Edit `wifi.conf` with local network details; adjust `keybow.json` only if needed.
4. In the Windows app, use **Settings → Set up Pi pairing**. Copy the exported Pi pairing JSON onto the SD card as `pi-pairing.json`; the runtime maps it to the existing bridge configuration format. Do not invent a new shared-key scheme.
5. Insert the card and power the Pi. Watch the boot LEDs.
6. On Windows, enable the physical Pi link and use the existing private-network firewall configuration. The desktop IP and port come from the pairing file. A DHCP reservation for the Windows PC is useful if its address changes.

No SSH or Raspberry Pi Imager is required in this path. The FAT32 boot partition remains readable by anyone with physical access, so Wi-Fi and pairing credentials on it are plaintext at rest. FAT32 does not enforce POSIX file permissions. Document this explicitly, use a trusted LAN and keep the card and exported configuration private. Copy needed secrets into protected RAM files, never log or commit them, never automatically write them back. Rotate credentials if a card or export is lost. Windows DPAPI protection remains unchanged.

## 5. Boot sequence and RGB diagnostics

Only one component should own GPIO and LEDs at a time. Initialize the hardware as early as practical in userspace, then use a single status/effects owner or an explicit handoff from the startup supervisor to the bridge. The LEDs cannot indicate stages before the kernel and hardware driver are available; use the Pi activity LED and optional development console for failures that happen that early.

| Stage | RGB feedback | Meaning |
| --- | --- | --- |
| 1. System starting | First 2 keys amber/yellow | Early userspace reached and RGB initialized |
| 2. Hardware ready | First 4 keys purple | GPIO and SPI initialized; optionally run a brief RGB sweep |
| 3. Wi-Fi connecting | Animated blue chase, progressing to 6 keys | Wireless interface up; association/authentication in progress |
| 4. Wi-Fi connected | All 12 keys briefly green | Associated and acquired a valid local IP address |
| 5. Desktop connecting | Dim amber breathing | Network ready, Windows listener not yet authenticated |
| 6. Desktop connected | All 12 keys cyan briefly, then existing app effects | Authenticated protocol handshake and initial state sync complete |
| Failure | N steady red keys for error code N; bounded retry continues | Configuration, driver, authentication or DHCP failure |

Distinguish missing or invalid configuration, Wi-Fi authentication failure, association timeout, DHCP timeout, desktop unreachable and desktop authentication rejected. Use the documented number of steadily lit red keys for each error, filling logical keys 0 upwards; unused keys stay off. Do not use the same success pattern for merely associating with the access point and obtaining an IP address. Do not claim desktop readiness until authentication and state sync succeed. Existing offline amber breathing and reconnect green sweep may be retained after startup.

Network/boot diagnostic state must not be confused with a red Codex approval card. Disable physical approvals until the existing authenticated, foreground-only arming conditions are met. Use moderate brightness, bounded timeouts and avoid blocking key handling for LED animation.

Logs should include timestamps or monotonic boot time, stage, result and safe error codes. Keep a bounded in-RAM log by default, with optional explicit export to a `diagnostics.log` file or developer console. Never continuously append to the SD card in normal mode. Writing diagnostic logs is an opt-in exception to the read-only policy and can compromise safe power removal while writing.

## 6. Network, security and offline behavior

- Preserve the existing mutual authentication with a 256-bit shared key, per-connection keys, HMAC-SHA256 frame signing, sequence numbers and replay rejection. Existing transport is authenticated but **not encrypted**; use a trusted private LAN, never expose port 8765 to the Internet. TLS is a separate possible enhancement.
- Preserve independent key-down/key-up events, multiple held keys, reconnect epoch/state resync, RGB ripples and the current 30 fps limit on LED frames.
- Keep approval/cancel logic on Windows. Preserve foreground review, fresh arming tokens, held-key release requirement, ambiguous chord rejection, lock/disconnect disarming, request expiry and audit behavior. No queued or offline action may later approve a Codex request.
- Preserve the existing Spotify routing for keys 5–11 and Codex controls for keys 0–4. Spotify runs on Windows, not on the Pi.
- Distinguish Wi-Fi health from desktop health. Retry each independently with capped backoff, restore state after reconnect, never busy-loop, and avoid requiring reboot after an access point or PC restart.
- If Wi-Fi fails, keep physical scanning and diagnostic LEDs operational. Optional USB HID can provide explicitly configured ordinary keyboard/macros, but must not emit approval actions or double-trigger events while connected over Wi-Fi. Default HID off until verified.
- Optional mDNS can make the Pi easier to find for debugging. Desktop discovery and pairing are separate; the currently configured desktop IP is the reliable baseline.
- Make SSH opt-in for development, key-only, with no hard-coded/default password. Keep the production image usable without SSH.
- Run the bridge with minimal required privileges and mount the boot partition read-only after boot; keep temporary files, logs and runtime state in RAM. No writable root filesystem or swap by default.

## 7. Performance targets

These are aspirational engineering targets, **not measurements or guarantees**:

| Metric | Target |
| --- | --- |
| Cold boot to usable local hardware | 5–15 seconds if feasible |
| Cold boot to Wi-Fi + desktop readiness | Measure separately; depends on network and PC availability |
| Compressed release size | 50–100 MB |
| Steady-state RAM use | Under 100 MB, subject to Python and firmware requirements |
| Manual install commands | Zero for end users |
| Power-loss resilience | Boot again reliably after ordinary unplugging |

Measure from power-on to first LED, hardware ready, IP acquired and authenticated desktop. Record peak and steady-state memory, compressed archive size, reconnect times and CPU usage while animating. Optimize only after establishing a working reference build.

## 8. Proposed repository structure

Add a parallel OS implementation; do not move or delete the existing application or firmware.

```text
keybow2040/
├── desktop/                 # existing Windows application
├── pi/                      # existing Pi implementation and tests
├── keybow_net/              # existing authenticated protocol
├── firmware/                # existing RP2040 firmware (unchanged)
├── docs/
│   └── keybow-ai-os-plan.md # this document
├── os/
│   ├── buildroot/           # pinned source or BR2_EXTERNAL integration
│   ├── configs/             # reproducible Pi Zero WH defconfig
│   ├── overlay/             # init, services and runtime config templates
│   ├── boot/                # FAT32 boot templates and sample user config
│   ├── scripts/             # build, packaging and validation helpers
│   └── tests/               # config, init and release validation
└── .github/
    └── workflows/
        └── build-os.yml
```

Prefer a small BR2_EXTERNAL tree or pinned upstream Buildroot reference rather than vendoring a full mutable copy. Exact filenames and packaging mechanism are implementation choices to confirm with the first build. Reuse existing repo modules rather than duplicating them in the OS overlay.

### CI and release

Use GitHub Actions on Linux to build the ARMv6 image, run existing application tests plus new OS tests, assemble the FAT32-ready ZIP, and publish a workflow artifact. For a tagged release, attach the ZIP, SHA-256 checksum, version/build metadata and license notices. Pin sources, separate caches by toolchain/config version, and exclude all real credentials, developer keys and logs from build artifacts. Validate required files and archive root layout; fail CI for absent Wi-Fi firmware, DTB, initramfs or app modules. Document Buildroot's source/license redistribution obligations.

## 9. Implementation milestones (handoff)

| ID | Work | Acceptance |
| --- | --- | --- |
| OS1 | Inspect Pi bridge and legacy image; choose pinned Buildroot and ARMv6 Pi Zero W defconfig; create os/ skeleton and Linux build script | Repeatable build produces bootable kernel, DTB, firmware and initramfs; FAT32 ZIP created; no unrelated repo changes |
| OS2 | Add initramfs startup, GPIO/SPI dependencies, real/mock hardware diagnostic and early RGB progress | Physical Pi boots from extracted ZIP, all 12 keys and LEDs pass diagnostic; no SSH required |
| OS3 | Add strict Wi-Fi config parser, wireless firmware, DHCP, status LEDs, bounded retries and RAM logs | WPA2 2.4 GHz connection obtains IP; incorrect credentials, missing AP and DHCP failure are distinguishable and recoverable |
| OS4 | Package the existing Python bridge and pairing export import; replace systemd assumptions with BusyBox startup/supervision | Existing Windows app connects with no protocol change; multiple key presses, RGB, Codex approval guards and Spotify regressions pass |
| OS5 | Read-only boot partition, watchdog, optional developer SSH, CI ZIP/checksum/licenses and end-user README | Repeated power cycles and forced disconnects recover; normal boot never writes to SD; artifacts contain no credentials |
| OS6 | Optional USB HID offline mode and optional mDNS/discovery improvements | Ordinary configured USB macros work without Wi-Fi; no stale approvals or duplicate actions; existing Wi-Fi behavior unchanged |
| OS7 | Hardware acceptance, timing and memory measurements, release and migration decision | Validated on original Pi Zero WH and Windows; only then consider making the new OS the recommended install |

**Current handoff:** Verify the FAT32 packaging build, then test a spare card on
the original Pi Zero W/WH. Record first LED, Wi-Fi/IP and desktop connection
timing and exercise all 12 keys, reconnects and steady red-key error codes. Do not claim
successful physical boot until verified on the device. Preserve the existing
implementation while the custom OS is being validated.

### Required tests and acceptance checklist

- Existing regression tests:
  - `python -m unittest discover -s pi/tests -v`
  - `python -m unittest discover -s keybow_net/tests -v`
  - `QT_QPA_PLATFORM=offscreen python -m unittest discover -s desktop/tests -v`
- Config parser: missing files, malformed values, special characters, no shell injection, redaction and safe defaults.
- Boot/release: ZIP layout, kernel/DTB architecture, initramfs contents, firmware and dependency inclusion, no credentials, startup ordering, retry limits and read-only mounting.
- Hardware: all 12 independent switches and LEDs; simultaneous keys; RGB boot/failure stages; optional HID if implemented.
- Network: wrong password, missing AP, DHCP failure, AP reboot, Windows listener disabled, wrong pairing key, desktop restart, IP change, reconnection, stale frame rejection.
- Windows: simulated and real supervised Codex turn, foreground/lock/disconnect and held-key safety, ambiguous approval chord, Spotify controls without duplicate events, audit.
- Reliability: unplug during ordinary runtime, repeated cold boot, supervisor restart, low memory and performance measurements. Do not claim a safe unplug guarantee during explicit SD writes.
- Record exact tested hardware and software versions and separate automated tests from physical validation; emulation alone cannot establish GPIO, SPI, Wi-Fi or USB gadget behavior.

## 10. References and open questions

- [Original Pimoroni Keybow firmware](https://github.com/pimoroni/keybow-firmware) — reference for FAT32 boot distribution and original hardware.
- [Original Keybow OS setup](https://learn-new.pimoroni.com/article/setting-up-the-keybow-os) — original installation workflow.
- [Pimoroni keybow-python](https://github.com/pimoroni/keybow-python) — existing GPIO/SPI driver dependency.
- [Buildroot](https://buildroot.org/) and [manual](https://buildroot.org/downloads/manual/manual.html) — preferred build system.
- [Pi Zero W headless Buildroot example](https://github.com/stfwi/rpi0w-buildroot-headless) — candidate Wi-Fi reference.
- [Kiwi wireless Keybow firmware](https://github.com/mrusme/kiwi) — candidate wireless reference.

External examples are starting points, not pinned or validated dependencies; check their availability, license, hardware target, maintenance and compatibility before reuse.

Open questions: ARMv6 compatibility of current Python GPIO dependencies; exact Pi firmware/NVRAM and DTB set; initramfs size and peak decompression memory; cold boot timing; Wi-Fi reliability; how best to transfer configuration securely; optional HID gadget support and key ownership; and physical testing availability. The proposed filenames, performance targets, LED details, and milestone split are design choices, not measured results. The first build should settle these incrementally, without a wholesale rewrite.
