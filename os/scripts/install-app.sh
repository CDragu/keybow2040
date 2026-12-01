#!/bin/sh
# Buildroot post-build hook: copy only the explicitly required Python modules.
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
target=${1:?Buildroot target directory required}
dest="$target/opt/keybow"
mkdir -p "$dest/pi" "$dest/keybow_net" "$dest/keybow" "$target/usr/share/licenses/keybow-python"
for module in __init__.py bridge.py service.py; do
    install -m 0644 "$repo/pi/$module" "$dest/pi/$module"
done
for module in __init__.py effects.py pairing.py protocol.py; do
    install -m 0644 "$repo/keybow_net/$module" "$dest/keybow_net/$module"
done
install -m 0644 "$repo/os/runtime/configure.py" "$dest/configure.py"
install -m 0644 "$repo/os/vendor/keybow/__init__.py" "$dest/keybow/__init__.py"
install -m 0644 "$repo/os/vendor/keybow/LICENSE" "$target/usr/share/licenses/keybow-python/LICENSE"
