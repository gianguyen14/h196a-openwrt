#!/usr/bin/env bash
# Stage an allowlist, never the build directory or a flash image.
set -euo pipefail
tree=${1:?OpenWrt directory}
profile=${2:?r0 or full}
dest=${3:?new staging directory}
case "$profile" in
  r0) ext=zImage ;;
  full) ext=uImage ;;
  *) exit 2 ;;
esac
out="$tree/bin/targets/sanechips/generic"
images=("$out"/*-zte_zxhn-h196a-v9-initramfs."$ext")
test "${#images[@]}" = 1
test -s "${images[0]}"
mkdir -- "$dest"
cp "${images[0]}" "$dest/"
cp "$tree/.config" "$dest/openwrt.config"
for file in "$out"/*.buildinfo "$out"/*-zte_zxhn-h196a-v9.manifest; do
    if [[ -s "$file" ]]; then cp "$file" "$dest/"; fi
done
kernel=("$tree"/build_dir/target-*/linux-sanechips_generic/linux-6.18.*/.config)
if [[ -s "${kernel[0]}" ]]; then cp "${kernel[0]}" "$dest/kernel.config"; fi
{
    echo "H196A V9 $profile - RAM ONLY. Khong nap qua web, khong ghi flash."
    echo "Experimental. Hardware boot and memory layout unverified. Test R0 first."
    echo "project=${GITHUB_SHA:?}"
    echo "openwrt=$(git -C "$tree" rev-parse HEAD)"
    echo "run=${GITHUB_RUN_ID:?} attempt=${GITHUB_RUN_ATTEMPT:?}"
} > "$dest/README.txt"
(
    cd "$out"
    sha256sum -- *-zte_zxhn-h196a-v9-*
) > "$dest/build-hashes.txt"
cp "${RUNNER_TEMP:?}/ram-check.log" "$dest/"
cd "$dest"
sha256sum -- * > SHA256SUMS
sha256sum -c SHA256SUMS
