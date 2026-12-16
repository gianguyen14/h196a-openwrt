#!/bin/bash
# Run on Linux outside of the QEMU tree. Use a fresh extraction and build path.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src=$(realpath "${1:?QEMU 10.0.13+ds source tree}")
out=${2:?new build directory}
python3 "$here/prepare.py" "$src"
mkdir "$out"
cd "$out"
"$src/configure" --target-list=arm-softmmu --without-default-devices \
  --disable-docs --disable-werror --disable-install-blobs --disable-tools \
  --disable-user --disable-gtk --disable-sdl --disable-vnc --disable-opengl \
  --disable-capstone --disable-slirp --disable-download --disable-plugins \
  --disable-debug-info --enable-fdt=system
ninja -j"${JOBS:-4}" qemu-system-arm
./qemu-system-arm -machine help | grep '^h196a-lab '
