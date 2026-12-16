#!/usr/bin/env bash
# Input is the sysupgrade tar already verified by check-full.py in this build.
set -euo pipefail
source_dir=${1:?input directory}
dest=${2:?new output directory}
images=("$source_dir"/*-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin)
test "${#images[@]}" = 1
test -s "${images[0]}"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -- "$dest"
printf 'QEMU only. Never flash these disks to hardware.\ncommit=%s\n' "${GITHUB_SHA:?}" > "$dest/README.txt"
sha256sum "${images[0]}" | cut -d' ' -f1 | sed 's/^/sysupgrade_sha256=/' >> "$dest/README.txt"
for part in kernel root; do
    tar -xOf "${images[0]}" "sysupgrade-zte_zxhn-h196a-v9/$part" > "$tmp/$part"
    test -s "$tmp/$part"
    printf '%s %s %s\n' "$part" "$(stat -c %s "$tmp/$part")" \
        "$(sha256sum "$tmp/$part" | cut -d' ' -f1)" >> "$dest/parts.txt"
    # Sector padding belongs to the VM transport only.
    truncate -s '%512' "$tmp/$part"
    qemu-img convert -f raw -O qcow2 "$tmp/$part" "$dest/$part.qcow2"
    qemu-img check -f qcow2 "$dest/$part.qcow2"
    qemu-img compare -f raw -F qcow2 "$tmp/$part" "$dest/$part.qcow2"
done
cd "$dest"
cat parts.txt
sha256sum README.txt parts.txt kernel.qcow2 root.qcow2 > SHA256SUMS
cat SHA256SUMS
