#!/usr/bin/env bash
# Prepare a pinned, reproducible full OpenWrt build tree for ZTE ZXHN H196A V9.
set -euo pipefail

project=$(cd "$(dirname "$0")/.." && pwd)
source_tree=${1:?usage: bash scripts/prepare-h196a.sh NEW_DIRECTORY}
revision=6b062ab3c4248edbb04fabe73045b2429de2ed4b

mkdir -- "$source_tree"
cd "$source_tree"
git init -q
git fetch --depth=1 https://github.com/ghahramani/openwrt.git "$revision"
git checkout -q --detach FETCH_HEAD
test "$(git rev-parse HEAD)" = "$revision"

# Pin SOURCE_DATE_EPOCH explicitly in version.date for reproducible builds
git log -1 --no-show-signature --format=%ct > version.date
SOURCE_DATE_EPOCH=$(cat version.date)
test "$SOURCE_DATE_EPOCH" = "1797101579"

# Pin exact feed commits (reproducible builds + fast shallow fetch via GitHub mirror)
PACKAGES_REV=38964b237e86f50b710b6784c883f0235d6435dd
LUCI_REV=87d7143d757972ffe29e266bb2f84a26cec22b51
cat > feeds.conf <<EOF
src-git packages https://github.com/openwrt/packages.git^${PACKAGES_REV}
src-git luci https://github.com/openwrt/luci.git^${LUCI_REV}
EOF
mkdir -p feeds
for spec in "packages:${PACKAGES_REV}" "luci:${LUCI_REV}"; do
    fname=${spec%%:*}
    frev=${spec#*:}
    mkdir -p "feeds/$fname"
    (
        cd "feeds/$fname"
        git init -q
        git fetch --depth=1 "https://github.com/openwrt/${fname}.git" "$frev"
        git checkout -q --detach FETCH_HEAD
        test "$(git rev-parse HEAD)" = "$frev"
    )
done
./scripts/feeds update -i
./scripts/feeds install -a

target=target/linux/sanechips
# Replace H3600 board files cleanly with H196A V9 target overlay
rm -rf "$target/base-files"
mkdir -p "$target/base-files" "$target/scripts" "$target/files/drivers/mtd/parsers"

cp "$project/target/image/Makefile" "$target/image/Makefile"
cp "$project/target/dts/"*.dts "$target/dts/"
cp "$project/target/files/drivers/mtd/parsers/zte_dualslot.c" "$target/files/drivers/mtd/parsers/"
cp "$project/target/patches-6.18/900-mtd-parsers-add-zte-dualslot.patch" "$target/patches-6.18/"
cp "$project/target/patches-mt76/"*.patch package/kernel/mt76/patches/
cp -a "$project/target/base-files/." "$target/base-files/"
chmod +x "$target/base-files/etc/board.d/01_leds" \
         "$target/base-files/etc/board.d/02_network" \
         "$target/base-files/etc/hotplug.d/ieee80211/05-fix-wifi-mac" \
         "$target/base-files/etc/init.d/h196a-trial" \
         "$target/base-files/etc/rc.wps/10-h196a-trial" \
         "$target/base-files/etc/uci-defaults/99-h196a-tuning" \
         "$target/base-files/usr/sbin/h196a-trial-daemon" \
         "$target/base-files/usr/sbin/h196a-trial-keep" \
         "$target/base-files/usr/sbin/zte-return-to-stock"
cp "$project/scripts/mkfactory-h196a.py" "$target/scripts/mkfactory-h196a.py"

# Enable dual-slot MTD parser and disable mtdsplit_squashfs/erofs in kernel config.
# mtdsplit_squashfs computes size==0 (MTDPART_SIZ_FULL) on exact-sized rootfs and
# creates a rogue rootfs_data overlapping the ZTE slot header at rootfs_end.
sed -i '/CONFIG_MTD_SPLIT_SQUASHFS_ROOT/d;/CONFIG_MTD_SPLIT_EROFS_ROOT/d' "$target/config-6.18"
cat >> "$target/config-6.18" <<'EOF'
# CONFIG_MTD_SPLIT_SQUASHFS_ROOT is not set
# CONFIG_MTD_SPLIT_EROFS_ROOT is not set
EOF
if ! grep -Fxq "CONFIG_MTD_ZTE_DUALSLOT_PARTS=y" "$target/config-6.18"; then
    echo "CONFIG_MTD_ZTE_DUALSLOT_PARTS=y" >> "$target/config-6.18"
fi

# Normalize overlay timestamps to pinned SOURCE_DATE_EPOCH and force targetinfo refresh
find "$target" package/kernel/mt76/patches -exec touch -hcd "@${SOURCE_DATE_EPOCH}" {} +
rm -rf tmp

cp "$project/target/seed.config" .config
make defconfig

for setting in \
    TARGET_sanechips_generic_DEVICE_zte_zxhn-h196a-v9 \
    SOFT_FLOAT \
    TARGET_ROOTFS_INITRAMFS \
    TARGET_ROOTFS_SQUASHFS \
    PACKAGE_luci \
    PACKAGE_kmod-nft-offload \
    PACKAGE_kmod-mt7603 \
    PACKAGE_kmod-mt7615e \
    PACKAGE_kmod-mt7663-firmware-ap \
    PACKAGE_wpad-mesh-mbedtls \
    PACKAGE_kmod-batman-adv \
    PACKAGE_batctl-default \
    PACKAGE_ubi-utils \
    BUILDBOT \
    REPRODUCIBLE_DEBUG_INFO; do
    if ! grep -Fxq "CONFIG_${setting}=y" .config; then
        echo "Missing required config setting: CONFIG_${setting}=y" >&2
        exit 1
    fi
done

for unset_setting in \
    ALL_NONSHARED \
    ALL_KMODS \
    PACKAGE_wpad-basic-mbedtls \
    COLLECT_KERNEL_DEBUG \
    SIGNED_PACKAGES \
    SIGN_EACH_PACKAGE \
    SIGN_FIRMWARE; do
    if grep -Fxq "CONFIG_${unset_setting}=y" .config; then
        echo "Unexpected enabled config setting: CONFIG_${unset_setting}=y" >&2
        exit 1
    fi
done

grep -Fxq 'CONFIG_KERNEL_BUILD_USER="builder"' .config || { echo "CONFIG_KERNEL_BUILD_USER not pinned" >&2; exit 1; }
grep -Fxq 'CONFIG_KERNEL_BUILD_DOMAIN="buildhost"' .config || { echo "CONFIG_KERNEL_BUILD_DOMAIN not pinned" >&2; exit 1; }

echo "Prepared H196A V9 OpenWrt build tree at $source_tree"
