#!/usr/bin/env bash
# Prepare a separate checkout. H3600 flash recipes do not apply to H196A.
set -euo pipefail
project=$(cd "$(dirname "$0")/.." && pwd)
source_tree=${1:?usage: bash scripts/prepare-r0.sh NEW_DIRECTORY}
revision=6b062ab3c4248edbb04fabe73045b2429de2ed4b
mkdir -- "$source_tree"
cd "$source_tree"
git init -q
git fetch --depth=1 https://github.com/ghahramani/openwrt.git "$revision"
git checkout -q --detach FETCH_HEAD
test "$(git rev-parse HEAD)" = "$revision"
target=target/linux/sanechips
cp "$project/r0/Makefile" "$target/image/Makefile"
cp "$project"/r0/*.dts "$target/dts/"
# Remove board-specific hooks only inside this new build checkout.
mv "$target/base-files" .h3600-base-files
cp "$project/r0/seed.config" .config
make defconfig
for setting in TARGET_sanechips_generic_DEVICE_zte_zxhn-h196a-v9 TARGET_ROOTFS_INITRAMFS SOFT_FLOAT; do
    if ! grep -Fxq "CONFIG_${setting}=y" .config; then
        echo "Missing required setting: $setting" >&2
        exit 1
    fi
done
