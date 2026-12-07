#!/bin/sh
# Run from any directory; Buildroot sources are kept outside this repository.
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
buildroot=${BUILDROOT_DIR:-"$repo/../buildroot-keybow"}
out=${OUTPUT_DIR:-"$repo/../keybow-build-output"}
revision=a6758069c24166b757580af1ea30d3304d9fd5d1
if [ ! -d "$buildroot/.git" ]; then
    git clone --branch 2025.02.9 --depth 1 https://github.com/buildroot/buildroot.git "$buildroot"
fi
actual=$(git -C "$buildroot" rev-parse HEAD)
if [ "$actual" != "$revision" ]; then
    echo "Buildroot checkout must be $revision (found $actual)" >&2
    echo "Check out the pinned revision in $buildroot and rerun." >&2
    exit 1
fi
if [ -n "$(git -C "$buildroot" status --porcelain)" ]; then
    echo "Buildroot checkout has local changes; refusing a non-reproducible build" >&2
    exit 1
fi
mkdir -p "$out"
# Buildroot expands this variable in the configured post-build script path.
KEYBOW_REPO=$repo
export KEYBOW_REPO
make -C "$buildroot" O="$out" BR2_DEFCONFIG="$repo/os/configs/keybow_pi0w_defconfig" defconfig
make -C "$buildroot" O="$out" "${@}"
