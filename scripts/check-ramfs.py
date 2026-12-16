"""Read embedded OpenWrt newc initramfs from an ARM XZ zImage. Static by default."""
import argparse
import hashlib
import lzma
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import zlib


def require(ok, why):
    if not ok:
        raise ValueError(why)


def align(n):
    return (n + 3) & ~3


def cpio(data, start):
    files = {}
    pos = start
    while pos + 110 <= len(data):
        require(data[pos:pos + 6] == b"070701", "newc marker")
        fields = [int(data[i:i + 8], 16) for i in range(pos + 6, pos + 110, 8)]
        mode, size, namesize = fields[1], fields[6], fields[11]
        pos += 110
        require(0 < namesize <= 4096 and pos + namesize <= len(data), "newc name size")
        require(data[pos + namesize - 1] == 0, "newc name terminator")
        name = data[pos:pos + namesize - 1].decode()
        pos = start + align(pos + namesize - start)
        require(pos + size <= len(data), "newc data size")
        if name == "TRAILER!!!":
            return files
        name = name.removeprefix("./").lstrip("/")
        require(".." not in name.split("/"), "newc parent path")
        if name not in files or size:
            files[name] = (mode, data[pos:pos + size])
        pos = start + align(pos + size - start)
    raise ValueError("missing trailer")


def ramfs(image):
    full = image.startswith(bytes.fromhex("27051956"))
    if full:
        _, hc, _, size, addr, entry, dc = struct.unpack_from(">7I", image)
        require(size + 64 == len(image) and addr == entry == 0x44008000, "uImage extent")
        require(zlib.crc32(image[:4] + bytes(4) + image[8:64]) == hc, "header CRC")
        image = image[64:]
        require(zlib.crc32(image) == dc, "kernel CRC")
    magic, start, end = struct.unpack_from("<III", image, 36)
    require(magic == 0x016f2818 and 48 <= end - start <= len(image) - 40, "ARM zImage")
    require(struct.unpack_from(">II", image, end - start) ==
            (0xd00dfeed, len(image) - (end - start)), "appended DTB")
    for match in re.finditer(b"\xfd7zXZ\x00", image[:end - start]):
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=256 << 20)
        try:
            kernel = decoder.decompress(image[match.start():end - start], max_length=128 << 20)
        except lzma.LZMAError:
            continue
        if not decoder.eof:
            continue
        for header in re.finditer(b"070701[0-9a-fA-F]{104}", kernel):
            try:
                files = cpio(kernel, header.start())
            except ValueError:
                continue
            if "init" in files and "bin/busybox" in files:
                return full, files
            break
    raise ValueError("missing XZ kernel with uncompressed newc initramfs")


def audit(image):
    full, files = ramfs(image)
    print("Full RAM" if full else "R0", "entries", len(files))
    require(files["init"][0] & 0o111 and b"INITRAMFS=1" in files["init"][1], "missing /init")
    require("sbin/init" in files and stat.S_ISCHR(files["dev/console"][0]), "init/console")
    busybox = files["bin/busybox"][1]
    require(busybox[:6] == b"\x7fELF\x01\x01" and struct.unpack_from("<H", busybox, 18)[0] == 40,
            "BusyBox architecture")
    require(struct.unpack_from("<I", busybox, 36)[0] & 0x600 == 0x200, "soft-float")
    if full:
        for name in ("www/cgi-bin/luci", "usr/sbin/uhttpd", "usr/sbin/dropbear",
                     "etc/board.d/02_network", "lib/upgrade/platform.sh"):
            require(name in files, "missing " + name)
        for module in ("mt7603e.ko", "mt7615e.ko"):
            require(any(k.endswith("/" + module) for k in files), "missing " + module)
    require(b"::askconsole:" in files["etc/inittab"][1], "missing console login")
    print("PASS embedded /init, /sbin/init, /dev/console, ARM soft-float BusyBox")
    print("File payload bytes", sum(len(data) for _, data in files.values()))
    print("BusyBox SHA256", hashlib.sha256(busybox).hexdigest())
    return files


def smoke(files):
    """Execute only our built BusyBox. Do not run the router init scripts."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "lib").mkdir()
        for src, target in (("lib/libc.so", "lib/ld-musl-arm.so.1"),
                            ("lib/libgcc_s.so.1", "lib/libgcc_s.so.1"),
                            ("bin/busybox", "busybox")):
            path = root / target
            path.write_bytes(files[src][1])
            path.chmod(0o700)
        command = ["qemu-arm", "-cpu", "cortex-a9", "-L", root, root / "busybox", "sh"]
        result = subprocess.check_output(command + ["-c", "echo ARM_USERSPACE_OK"], timeout=10)
        require(result.strip() == b"ARM_USERSPACE_OK", "BusyBox smoke test")
        subprocess.run(command + ["-n"], input=files["init"][1], check=True, timeout=10)
        print("PASS QEMU Cortex-A9 userspace, BusyBox and /init syntax")
        if "lib/upgrade/platform.sh" in files:
            repo = Path(__file__).resolve().parents[1]
            script = repo / "target/base-files/lib/upgrade/platform.sh"
            require(files["lib/upgrade/platform.sh"][1] == script.read_bytes(),
                    "different platform.sh revision, check out the image commit")
            subprocess.run(command + ["scripts/test-upgrade-guards.sh"], cwd=repo,
                           check=True, timeout=30)
            print("PASS RAM BusyBox with byte-identical platform.sh, mocked MTD")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--qemu", action="store_true",
                        help="Execute BusyBox from a trusted local build under qemu-arm")
    args = parser.parse_args()
    files = audit(args.file.read_bytes())
    if args.qemu:
        smoke(files)
