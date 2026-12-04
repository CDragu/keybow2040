#!/bin/sh
# Verify the image, not just the Buildroot configuration.
set -eu
image=${1:?rootfs.cpio.gz path required}
listing=$(mktemp)
trap 'rm -f "$listing"' EXIT HUP INT TERM
gzip -dc "$image" | cpio -it --quiet > "$listing"
for path in etc/init.d/S99keybow opt/keybow/supervisor.py opt/keybow/configure.py opt/keybow/startup_leds.py opt/keybow/diagnostics.py opt/keybow/bridge_runner.py opt/keybow/pi/bridge.py opt/keybow/pi/service.py \
    opt/keybow/keybow_net/protocol.py opt/keybow/keybow/__init__.py \
    usr/share/licenses/keybow-python/LICENSE; do
    if ! grep -Fxq "./$path" "$listing" && ! grep -Fxq "$path" "$listing"; then
        echo "Missing required rootfs file: $path" >&2
        exit 1
    fi
done
if ! grep -Eq '(^|/)RPi/_GPIO[^/]*\.so$' "$listing"; then
    echo 'Missing compiled RPi.GPIO module' >&2; exit 1
fi
if ! grep -Eq '(^|/)spidev[^/]*\.so$' "$listing"; then
    echo 'Missing compiled spidev module' >&2; exit 1
fi
