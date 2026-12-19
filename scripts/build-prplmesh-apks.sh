#!/usr/bin/env bash
# Build reproducible prplMesh 6.0.1 + runtime dependency .apk bundle for ZTE ZXHN H196A V9
# (sanechips/generic, arm_cortex-a9_musl_eabi soft-float, Linux 6.18).
#
# Usage:
#   bash scripts/build-prplmesh-apks.sh /path/to/prepared-openwrt-tree [OUTPUT_DIR]
set -euo pipefail

project=$(cd "$(dirname "$0")/.." && pwd)
tree=${1:?usage: bash scripts/build-prplmesh-apks.sh OPENWRT_TREE [OUTPUT_DIR]}
out_dir=${2:-"$tree/prplmesh-apks-out"}

export FORCE_UNSAFE_CONFIGURE=1
export SOURCE_DATE_EPOCH=1797101579
export KBUILD_BUILD_USER=builder
export KBUILD_BUILD_HOST=buildhost
export TZ=UTC
export LC_ALL=C

cd "$tree"
test -f .config || { echo "Missing .config in $tree (run scripts/prepare-h196a.sh first)" >&2; exit 1; }

rm -rf package/network/utils/prplmesh-stock
cp -a "$project/package/prplmesh-stock" package/network/utils/prplmesh-stock
chmod +x package/network/utils/prplmesh-stock/files/prplmesh.init
find package/network/utils/prplmesh-stock -exec touch -hcd "@${SOURCE_DATE_EPOCH}" {} +

grep -vE '^CONFIG_PACKAGE_(prplmesh-stock|prplmesh-agent|hostapd-utils|wpa-cli|libstdcpp|libopenssl|libnl-core|libnl-genl|libnl-route)[= ]|^# CONFIG_PACKAGE_(prplmesh-stock|prplmesh-agent|hostapd-utils|wpa-cli|libstdcpp|libopenssl|libnl-core|libnl-genl|libnl-route) ' .config > .config.prpl.tmp
cat >> .config.prpl.tmp <<'EOF'
CONFIG_PACKAGE_prplmesh-stock=m
CONFIG_PACKAGE_prplmesh-agent=m
CONFIG_PACKAGE_hostapd-utils=m
CONFIG_PACKAGE_wpa-cli=m
CONFIG_PACKAGE_libstdcpp=m
CONFIG_PACKAGE_libopenssl=m
CONFIG_PACKAGE_libnl-core=m
CONFIG_PACKAGE_libnl-genl=m
CONFIG_PACKAGE_libnl-route=m
EOF
mv .config.prpl.tmp .config
rm -rf tmp
make defconfig

jobs=${JOBS:-$(nproc)}
make -j"$jobs" \
    package/libs/toolchain/compile \
    package/libs/libnl/compile \
    package/libs/openssl/compile \
    package/network/services/hostapd/compile \
    package/network/utils/prplmesh-stock/compile

mkdir -p "$out_dir"
cp -f \
    bin/packages/arm_cortex-a9/base/prplmesh-agent-6.0.1-r5.apk \
    bin/packages/arm_cortex-a9/base/prplmesh-stock-6.0.1-r5.apk \
    bin/targets/sanechips/generic/packages/libstdcpp6-15.3.0-r5.apk \
    bin/packages/arm_cortex-a9/base/libopenssl3-3.5.9-r2.apk \
    bin/packages/arm_cortex-a9/base/libnl-core200-3.12.0-r2.apk \
    bin/packages/arm_cortex-a9/base/libnl-genl200-3.12.0-r2.apk \
    bin/packages/arm_cortex-a9/base/libnl-route200-3.12.0-r2.apk \
    bin/packages/arm_cortex-a9/base/hostapd-utils-2026.12.03~96e58eab-r4.apk \
    bin/packages/arm_cortex-a9/base/wpa-cli-2026.12.03~96e58eab-r4.apk \
    "$out_dir/"

(cd "$out_dir" && LC_ALL=C sha256sum *.apk > sha256sums-unsigned.txt)

if [ -n "${SIGN_KEY:-}" ]; then
    apk_bin="$tree/staging_dir/host/bin/apk"
    pub_key="$out_dir/h196a-openwrt.pem"
    openssl ec -in "$SIGN_KEY" -pubout -out "$pub_key" 2>/dev/null
    tmp_keys=$(mktemp -d)
    trap 'rm -rf "$tmp_keys"' EXIT
    cp -f "$pub_key" "$tmp_keys/h196a-openwrt.pem"
    (
        cd "$out_dir"
        for f in *.apk; do
            "$apk_bin" adbsign --allow-untrusted --sign-key "$SIGN_KEY" "$f"
        done
        "$apk_bin" mkndx --keys-dir "$tmp_keys" --sign-key "$SIGN_KEY" --output packages.adb *.apk
        "$apk_bin" verify --keys-dir "$tmp_keys" *.apk packages.adb
        LC_ALL=C sha256sum *.apk packages.adb h196a-openwrt.pem > sha256sums.txt
        cat sha256sums.txt
    )
    echo "Wrote SIGNED H196A prplMesh 6.0.1 .apk bundle to $out_dir"
else
    cp -f "$out_dir/sha256sums-unsigned.txt" "$out_dir/sha256sums.txt"
    cat "$out_dir/sha256sums.txt"
    echo "Wrote unsigned reproducible H196A prplMesh 6.0.1 .apk bundle to $out_dir"
fi
