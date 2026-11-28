KEYBOW OFFLINE BOOT DIAGNOSTIC — original 12-key Pi Zero WH

Targets Raspberry Pi OS Lite (32-bit) with systemd and Python 3; NOT the
old custom Keybow Lua SD image, and NOT the RP2040 Keybow 2040.
No Internet, SSH, pip, or apt is needed for installation. Wi-Fi settings
are not changed. Back up your SD card before editing.

WINDOWS INSTALLATION (existing Raspberry Pi OS SD card)
1. Shut down the Pi, remove the SD card, insert it into your PC. Open
   the small FAT partition (typically bootfs). Do not format the Linux partition.
2. Back up config.txt and cmdline.txt to your PC. Copy only the three files
   keybow-boot.py, keybow-install.sh, keybow-diagnostic.enabled into the
   root of bootfs, beside config.txt and cmdline.txt.
3. If cmdline.txt already contains systemd.run=, systemd.unit=, or
   systemd.run_* options, STOP. Let Raspberry Pi Imager finish its own
   first boot before using this installer; do not overwrite its hook.
4. At the very end of config.txt, add the two lines below (if SPI is
   already enabled, this is still harmless in a standard OS config):
       [all]
       dtparam=spi=on
5. Open cmdline.txt in Notepad. Keep ALL original text on ONE line.
   Append a single space and the following exact suffix (Bookworm or
   later; bootfs is mounted as /boot/firmware):
 systemd.run="/bin/bash /boot/firmware/keybow-install.sh" systemd.run_success_action=reboot systemd.run_failure_action=none systemd.unit=kernel-command-line.target
   For Bullseye or older Raspberry Pi OS using /boot, use instead:
 systemd.run="/bin/bash /boot/keybow-install.sh" systemd.run_success_action=reboot systemd.run_failure_action=none systemd.unit=kernel-command-line.target
   Do not add a second line or save as cmdline.txt.txt. Save as UTF-8
   without BOM or plain ASCII. Use only the applicable suffix.
6. Safely eject and boot. The first boot installs the service and
   automatically reboots once. No LED sequence is promised during the
   installation boot. On following normal boots, the LED sequence starts
   when Linux/systemd and SPI are available. Allow several minutes on a Pi Zero.

WHITE sweep: Linux diagnostic started. BLUE pulse: searching for Wi-Fi.
AMBER: associated but no usable IPv4. CYAN: Wi-Fi + IP, no local SSH banner.
GREEN: Wi-Fi + IP + local SSH banner. RED flashes: disconnected for 45 s.
PURPLE: no wireless interface detected. The monitor continues to retry.
Green does NOT prove your Windows PC can reach or authenticate to the Pi.

If SSH fails, check the SD card on your PC: keybow-install.log records the
installer, keybow-status.txt contains the latest state, IP, hostname,
gateway, local SSH check and any SPI error; keybow-boot.log records changes.
If none of these files appear, Linux may not have mounted the boot partition
or the hook path/OS may be wrong. Restore cmdline.txt from your PC backup.
If installation fails, the original boot suffix may remain; restore the
backup before trying normal boot. No automatic reboot on installer failure.

To stop diagnostic mode and restore normal Keybow operation, safely power off
and remove keybow-diagnostic.enabled from bootfs, then boot again. The known
project keybow-diag@ and keybow-bridge@ services are conditionally skipped
while this marker is present, so they cannot overwrite the LEDs. Their
original enablement is unchanged. Other custom LED services must be stopped
separately. Recreate the marker to reenable diagnostic mode. The installed
service remains present but skips startup without the marker.

The script does not enable SSH, change Wi-Fi credentials or prove external
network reachability. Python and iproute2 are expected from Raspberry Pi OS;
iw and nmcli are optional. Actual Keybow hardware testing is still required.

DEVELOPER CHECKS (Linux, no Pi required)
From the repository root:
    python3 -m unittest discover -s pi/boot-diagnostic -v
    bash -n pi/boot-diagnostic/keybow-install.sh
These checks validate state classification and APA102 frame encoding;
they do not exercise the real SPI device or install the systemd service.
