#!/usr/bin/env bash
# Lightweight local regression suite. No Linux build, firmware, or board required.
set -euo pipefail
src=${1:?pinned OpenWrt source tree}
headers=${2:?Linux include directory with dt-bindings}
test "$(git -C "$src" rev-parse HEAD)" = 6b062ab3c4248edbb04fabe73045b2429de2ed4b
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
soc="$src/target/linux/sanechips"
mkdir -p "$work/zte"
sed -n '/^@@/,$ { /^+/s/^+//p; }' "$soc"/patches-6.18/026-ARM-dts-*.patch > "$work/zte/zx279128s.dtsi"
compile_dts() {
    cpp -P -nostdinc -I"$work" -I"$soc/files/include" -I"$headers" \
        -undef -D__DTS__ -x assembler-with-cpp "$1" | dtc -I dts -O dtb -o "$2"
}
name=zx279128s-zte-zxhn-h196a-v9
compile_dts "r0/$name.dts" "$work/r0.dtb"
compile_dts "target/dts/$name-ram.dts" "$work/ram.dtb"
compile_dts "target/dts/$name.dts" "$work/flash.dtb"
python3 scripts/check-r0.py --dtb-only "$work/r0.dtb"
python3 scripts/test-ram.py "$work/ram.dtb" "$work/flash.dtb"
sh scripts/test-upgrade-guards.sh
