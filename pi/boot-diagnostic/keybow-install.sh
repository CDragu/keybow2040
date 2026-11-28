#!/bin/bash
# Launched once by systemd.run from the FAT boot partition.
set -eu
BOOT=$(cd -- "$(dirname -- "$0")" && pwd)
exec >> "$BOOT/keybow-install.log" 2>&1
trap 'echo "Installation failed at line $LINENO (exit $?). Restore cmdline.txt from the backup if needed."' ERR
printf '\nKeybow diagnostic installer: %s\n' "$(date -Is)"
[ -f "$BOOT/keybow-boot.py" ]
[ -f "$BOOT/keybow-diagnostic.enabled" ]
[ -x /usr/bin/python3 ]
install -d -m 755 /usr/local/lib/keybow-boot-diagnostic
install -m 644 "$BOOT/keybow-boot.py" /usr/local/lib/keybow-boot-diagnostic/boot.py
cat > /etc/systemd/system/keybow-boot-diagnostic.service <<'UNIT'
[Unit]
Description=Keybow offline boot and Wi-Fi diagnostic
After=local-fs.target systemd-udev-trigger.service
ConditionPathExists=|/boot/firmware/keybow-diagnostic.enabled
ConditionPathExists=|/boot/keybow-diagnostic.enabled

[Service]
Type=simple
ExecStart=/usr/bin/python3 /usr/local/lib/keybow-boot-diagnostic/boot.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
# In diagnostic mode only, prevent the known project services competing for SPI.
for template in keybow-diag@.service keybow-bridge@.service; do
    dir="/etc/systemd/system/$template.d"
    install -d -m 755 "$dir"
    cat > "$dir/90-keybow-offline-diagnostic.conf" <<'UNIT'
[Unit]
ConditionPathExists=!/boot/firmware/keybow-diagnostic.enabled
ConditionPathExists=!/boot/keybow-diagnostic.enabled
UNIT
done
systemctl enable keybow-boot-diagnostic.service
# Remove only our own exact suffix; preserve all other boot arguments.
/usr/bin/python3 - "$BOOT/cmdline.txt" "$BOOT/keybow-install.sh" <<'PY'
import os, pathlib, sys
p = pathlib.Path(sys.argv[1]); script = sys.argv[2]
suffix = ' systemd.run="/bin/bash ' + script + '" systemd.run_success_action=reboot systemd.run_failure_action=none systemd.unit=kernel-command-line.target'
line = p.read_text().rstrip('\r\n')
if not line.endswith(suffix) or '\n' in line:
    raise SystemExit('Unexpected cmdline.txt suffix; no changes made to cmdline.txt')
tmp = p.with_name('keybow-cmdline.tmp')
with tmp.open('w') as out:
    out.write(line[:-len(suffix)] + '\n'); out.flush(); os.fsync(out.fileno())
tmp.replace(p)
PY
printf 'Installation successful; rebooting into normal Raspberry Pi OS.\n'
sync
