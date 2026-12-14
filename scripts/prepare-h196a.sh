#!/usr/bin/env bash
# Prepare a pinned, reproducible full OpenWrt build tree for ZTE ZXHN H196A V9.
set -euo pipefail

project=$(cd "$(dirname "$0")/.." && pwd)
source_tree=${1:?usage: bash scripts/prepare-h196a.sh NEW_DIRECTORY [STOCK_BIN_FOR_BASE_EEPROM]}
stock_bin=${2:-}
revision=6b062ab3c4248edbb04fabe73045b2429de2ed4b

mkdir -- "$source_tree"
cd "$source_tree"
git init -q
git fetch --depth=1 https://github.com/ghahramani/openwrt.git "$revision"
git checkout -q --detach FETCH_HEAD
test "$(git rev-parse HEAD)" = "$revision"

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
cp "$project/target/dts/zx279128s-zte-zxhn-h196a-v9.dts" "$target/dts/"
cp "$project/target/files/drivers/mtd/parsers/zte_dualslot.c" "$target/files/drivers/mtd/parsers/"
cp "$project/target/patches-6.18/900-mtd-parsers-add-zte-dualslot.patch" "$target/patches-6.18/"
cp -a "$project/target/base-files/." "$target/base-files/"
chmod +x "$target/base-files/etc/board.d/02_network" \
         "$target/base-files/etc/hotplug.d/firmware/11-mt76-caldata" \
         "$target/base-files/etc/hotplug.d/ieee80211/05-fix-wifi-mac" \
         "$target/base-files/usr/sbin/zte-return-to-stock"
cp "$project/scripts/mkfactory-h196a.py" "$target/scripts/mkfactory-h196a.py"

# Enable dual-slot MTD parser in kernel config
if ! grep -Fxq "CONFIG_MTD_ZTE_DUALSLOT_PARTS=y" "$target/config-6.18"; then
    echo "CONFIG_MTD_ZTE_DUALSLOT_PARTS=y" >> "$target/config-6.18"
fi

# Optionally stage owner's stock base Wi-Fi EEPROM templates offline (never committed to Git)
if [ -n "$stock_bin" ]; then
    tmp_ext=$(mktemp -d)
    trap 'rm -rf "$tmp_ext"' EXIT
    python3 "$project/scripts/extract-stock-evidence.py" "$stock_bin" --extract-dir "$tmp_ext"
    mkdir -p files/lib/firmware/mediatek
    cp "$tmp_ext/rootfs/etc/Wireless/MT7603e/MT7603E_EEPROM.bin" files/lib/firmware/mediatek/h196a-stock-mt7603.bin
    cp "$tmp_ext/rootfs/etc/Wireless/MT7613E/MT7613E_EEPROM.bin" files/lib/firmware/mediatek/h196a-stock-mt7613.bin
    echo "Staged offline stock base Wi-Fi EEPROM fallbacks into files/lib/firmware/mediatek/"
fi

cp "$project/target/seed.config" .config
make defconfig

for setting in \
    TARGET_sanechips_generic_DEVICE_zte_zxhn-h196a-v9 \
    SOFT_FLOAT \
    TARGET_ROOTFS_SQUASHFS \
    PACKAGE_luci \
    PACKAGE_kmod-mt7603 \
    PACKAGE_kmod-mt7615e \
    PACKAGE_kmod-mt7663-firmware-ap; do
    if ! grep -Fxq "CONFIG_${setting}=y" .config; then
        echo "Missing required config setting: CONFIG_${setting}=y" >&2
        exit 1
    fi
done

echo "Prepared H196A V9 OpenWrt build tree at $source_tree"
