#!/usr/bin/env python3
"""Pack OpenWrt kernel + SquashFS rootfs into a stock-web-flashable ZTE H196A V9 factory.bin.

Geometry, header fields, and validation rules are directly derived from stock
V9.0.0C8_VN1 (SHA-256 7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b)
and verified against unmodified stock /bin/cspd and /bin/fw_flashing under qemu-arm:
  - Outer magic 99999999 44444444 55555555 aaaaaaaa + signlen=0 (VerifySign bypasses RSA)
  - 512-byte ZTE version header at 0x14..0x213
  - version="V9.0.0C99_OWRT" > all Viettel C3..C18 (passes downUpgradeCheck)
  - key1=0x266, key2=0x1, product="ZXHN H196AV9", bootIncl=0
  - 32-byte ZTE slot marker + legacy uImage (load/entry 0x40008000) padded to 4 MiB
  - SquashFS rootfs padded with 0xFF to 128 KiB eraseblock boundary
  - Total package strictly < 20 MiB (/var tmpfs limit on stock H196A V9)
"""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib

OUTER_MAGIC = bytes.fromhex("999999994444444455555555aaaaaaaa")
INNER_MAGIC = bytes.fromhex("333333336666666699999999cccccccc")
SLOT_MARKER = bytes.fromhex("33333333cccccccc88888888dddddddd") + (b"\xff" * 16)

ERASESIZE = 0x20000        # 128 KiB Winbond W25N01GV
KERNEL_SLOT = 0x400000     # 4 MiB fixed kernel extent -> rootfs at slot+0x400000
SLOT_SPAN = 0x1900000      # 25 MiB per A/B bank
SLOT_A_BASE = 0x00700000
SLOT_B_BASE = 0x02000000
VAR_TMPFS_MAX = 18 * 1024 * 1024  # Conservative ceiling below 20 MiB /var tmpfs


def require(cond, msg):
    if not cond:
        raise SystemExit("mkfactory-h196a: " + msg)


def align_up(val, step):
    return ((val + step - 1) // step) * step


def put_cstr(buf, off, maxlen, text):
    raw = text.encode("ascii")
    require(len(raw) < maxlen, f"string too long for {maxlen}B field: {text!r}")
    buf[off:off + maxlen] = b"\x00" * maxlen
    buf[off:off + len(raw)] = raw


def build_factory(kernel_bytes, rootfs_bytes, version="V9.0.0C99_OWRT",
                  build_ts="20261214000000", product="ZXHN H196AV9",
                  key1=0x266, key2=0x1):
    # Accept kernel with or without the 32-byte ZTE slot marker
    if kernel_bytes.startswith(SLOT_MARKER):
        uimage = kernel_bytes[32:]
    else:
        uimage = kernel_bytes

    require(len(uimage) > 64, "kernel uImage too short")
    magic, _, _, size, load, entry, _ = struct.unpack_from(">7I", uimage, 0)
    require(magic == 0x27051956, f"kernel is not a legacy uImage (magic={magic:#x})")
    require(load == 0x40008000 and entry == 0x40008000,
            f"unexpected uImage load/entry ({load:#x}/{entry:#x}), expected 0x40008000")
    require(size == len(uimage) - 64, "uImage payload size mismatch")
    require(32 + len(uimage) <= KERNEL_SLOT,
            f"kernel ({32 + len(uimage)} bytes) exceeds 4 MiB kernel slot")
    require(rootfs_bytes[:4] == b"hsqs", "rootfs must be little-endian SquashFS ('hsqs')")

    # Build kernel block: [32B slot marker][uImage][0x00 pad to 4 MiB]
    k_block = bytearray(KERNEL_SLOT)
    k_block[0:32] = SLOT_MARKER
    k_block[32:32 + len(uimage)] = uimage
    k_extent = KERNEL_SLOT - 32  # ceil(k_extent / 128KiB) == 0x400000 (cspboot rule)

    # Build rootfs block: [SquashFS][0xFF pad to 128 KiB]
    r_pad_len = align_up(len(rootfs_bytes), ERASESIZE)
    r_block = bytearray(b"\xff" * r_pad_len)
    r_block[:len(rootfs_bytes)] = rootfs_bytes

    body = bytes(k_block) + bytes(r_block)
    # Require >= 2 MiB free inside 25 MiB slot for header (128 KiB) + rootfs_data overlay
    require(len(body) + 16 * ERASESIZE <= SLOT_SPAN,
            f"body ({len(body)} bytes) leaves insufficient space for header + overlay in 25 MiB slot")
    total_len = 20 + 512 + len(body)
    require(total_len <= VAR_TMPFS_MAX,
            f"factory image ({total_len} bytes) exceeds safe /var tmpfs limit ({VAR_TMPFS_MAX})")

    # Construct 512-byte ZTE version header matching stock V9.0.0C8_VN1 verbatim
    hdr = bytearray(512)
    struct.pack_into("<II", hdr, 0x08, key1, key2)
    put_cstr(hdr, 0x10, 32, version)
    struct.pack_into("<I", hdr, 0x2C, 1)
    struct.pack_into("<I", hdr, 0x30, len(body))
    struct.pack_into("<3I", hdr, 0x34, k_extent, 0x234, zlib.crc32(k_block[32:]))
    struct.pack_into("<3I", hdr, 0x40, r_pad_len, 0x214 + KERNEL_SLOT, zlib.crc32(r_block))
    # Dual-bank descriptors (25 MiB each)
    struct.pack_into("<4I", hdr, 0x4C, SLOT_A_BASE, SLOT_SPAN, 0, 0x01000000)
    struct.pack_into("<4I", hdr, 0x5C, SLOT_B_BASE, SLOT_SPAN, 0, 0x01000000)
    put_cstr(hdr, 0x6C, 32, product)
    struct.pack_into("<I", hdr, 0x8C, 0)  # bootIncl=0 (never flash bootloader)
    struct.pack_into("<II", hdr, 0x9C, 1, 1)
    struct.pack_into("<I", hdr, 0xA4, zlib.crc32(hdr[:0xA4]))
    put_cstr(hdr, 0xA8, 16, build_ts)
    struct.pack_into("<4I", hdr, 0xBC, 0xFFFFFFFF, 0xFFFFFFFF, 0x08000000, 0x00010000)
    hdr[0xF4:0x104] = INNER_MAGIC
    # Stock BitVidMap + version gate area (+0x191..+0x1DB = 0xFF)
    for idx in range(0x191, 0x1DC):
        hdr[idx] = 0xFF
    # Vendor bank write windows [0x00700000, 0x02000000) and [0x02000000, 0x03900000)
    struct.pack_into("<4I", hdr, 0x1E0,
                     SLOT_A_BASE, SLOT_A_BASE + SLOT_SPAN,
                     SLOT_B_BASE, SLOT_B_BASE + SLOT_SPAN)
    struct.pack_into("<3I", hdr, 0x1F0, 0, 1, 0)  # slotStart, serial, isNew (updated by fw_flashing)
    struct.pack_into("<I", hdr, 0x1FC, zlib.crc32(hdr[:0x1FC]))

    out = OUTER_MAGIC + struct.pack("<I", 0) + bytes(hdr) + body

    # Self-verify generated image
    require(zlib.crc32(out[0x14:0x14 + 0xA4]) == struct.unpack_from("<I", out, 0x14 + 0xA4)[0], "crc1")
    require(zlib.crc32(out[0x14:0x14 + 0x1FC]) == struct.unpack_from("<I", out, 0x14 + 0x1FC)[0], "crc2")
    require(0x214 + align_up(k_extent, ERASESIZE) == 0x214 + KERNEL_SLOT, "cspboot rootfs alignment")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--rootfs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", default="V9.0.0C99_OWRT")
    parser.add_argument("--build", default="20261214000000")
    args = parser.parse_args()

    factory = build_factory(
        args.kernel.read_bytes(),
        args.rootfs.read_bytes(),
        version=args.version,
        build_ts=args.build,
    )
    args.out.write_bytes(factory)
    print(f"Wrote {args.out}: {len(factory)} bytes ({len(factory)/(1024*1024):.2f} MiB), "
          f"SHA256 {hashlib.sha256(factory).hexdigest()}")


if __name__ == "__main__":
    main()
