KEYBOW AI OS - EXPERIMENTAL HARDWARE TEST BUILD

For the original 12-key Pimoroni Keybow with Raspberry Pi Zero W/WH.
This build has automated checks but has not been physically boot-tested.

SET UP A SPARE CARD
1. Back up the existing card. Use a spare microSD with an MBR partition table
   and its first primary partition formatted FAT32 (not exFAT).
2. Extract the CONTENTS of keybow-ai-os.zip directly into that partition.
   bootcode.bin and config.txt must be at the root, not inside a folder.
3. Copy wifi.conf.example to wifi.conf. Edit the network name, password and
   two-letter country code. Use a 2.4 GHz WPA2-Personal network.
4. In the Windows Keybow app, export the Pi pairing settings. Copy that export
   to the card root as pi-pairing.json. Enable the physical Pi link on Windows.
5. Safely eject the card, insert it in the Pi and connect power.

This card boots the custom OS directly. No Raspberry Pi Imager, separate
Raspberry Pi OS installation, package installation or SSH is required.
Normal runtime uses RAM and keeps the FAT32 boot partition read-only except
for brief, bounded diagnostic snapshots after failures.
Settings changes require editing the card on a PC and rebooting.

Wi-Fi and pairing files contain plaintext secrets. Keep the card/export
private. The ZIP deliberately includes neither wifi.conf nor pairing secrets.
If Windows changes IP address, export the pairing settings again.

LED GUIDE
RGB across all 12 keys, then a cyan pixel walks keys 0-11: LED self-test.
Four purple keys: GPIO/SPI initialized.
Blue chase on first six keys: associating with Wi-Fi.
Six blue keys plus a chase on the others: waiting for DHCP/IP address.
All green briefly: Wi-Fi associated and a usable IPv4 address acquired.
Amber breathing: waiting for the Windows connection and initial state.
Existing app effects: authenticated desktop state received.
Fast connections may go directly to the app effects.

Error N lights N keys steadily red; all remaining keys stay off.
Count red keys, not flashes. Keys fill from bottom-left, left to right across
each row, then upwards (logical keys 0-11). Eight red keys means code 8.
The display changes automatically when the error changes or clears.
 1 = boot partition unavailable       6 = Wi-Fi association timeout
 2 = Wi-Fi settings missing/invalid   7 = DHCP/IP address timeout
 3 = pairing settings missing/bad     8 = desktop unavailable/state pending
 4 = wireless driver/control missing  9 = desktop authentication/protocol error
 5 = Wi-Fi authentication failure    10 = bridge failed; restart pending
Retries continue automatically. An absent access point and some password
failures can both cause code 6; code 5 requires an explicit WPA failure event.
An authentication rejection that simply closes the socket can show code 8.
No Keybow light before userspace can indicate a firmware/kernel/card problem;
check the Pi activity LED and record its pattern for troubleshooting.
The LED self-test does not prove the switches work: test all 12 keys with
the Windows app after connection. This build does not enable USB HID or SSH.

FAILURE LOG ON THE CARD
If an error persists, leave the Pi powered for at least 60 seconds to capture
the latest report. Power it off, put the card in the PC, and inspect
KEYBOW-LOG.json in the card root. No SSH is needed to retrieve this report.
It records the image revision, kernel, boot identifier, uptime, recent stage
codes, child exit codes and classified exceptions with stack locations.
Passwords, SSIDs, addresses, pairing keys, raw exception messages, raw stderr,
source lines and local variables are excluded. Unknown exceptions retain
their type and stack locations rather than their potentially sensitive text.

The file is at most 64 KB, retains at most 32 events, and is updated at most
once a minute after the first failure. Repeated identical adjacent events
are coalesced. Writes briefly remount the boot partition writable, flush and
replace the report, then remount it read-only. Do not remove power during a
write; atomic replacement reduces incomplete reports but cannot guarantee
protection against power loss. A healthy boot leaves the previous report
available, so check its boot identifier and image revision.

For strictly read-only operation, create an empty file named disable-sd-logging
in the card root. Failures before userspace starts, an unmountable/unwritable
card, or a sudden power failure may prevent any report from being saved.

VERIFY AND REPORT
The accompanying .sha256 file checks the ZIP. SHA256SUMS inside checks the
original extracted files before adding your settings. VERSION.json records
the exact source/build revisions. Report those revisions and the LED pattern.
Keep the original card as a recovery option during physical testing.

LICENSES AND SOURCE
LICENSES contains Buildroot's target license manifest/notices and the Keybow
library license. The same GitHub Actions run publishes a separate
keybow-os-legal-info artifact with the collected corresponding source and
Buildroot legal-info README (including any collection warnings).
Build recipes and application source: https://github.com/CDragu/keybow2040
Use the application commit in VERSION.json. The source bundle also carries
the exact application source and Buildroot build recipes. These are development
artifacts, not a published or physically validated release.
