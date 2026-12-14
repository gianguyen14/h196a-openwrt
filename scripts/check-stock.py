"""Read-only checks for the ZXHN H196A V9.0.0C8_VN1 reference update."""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib


REFERENCE = "7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b"


def require(ok, description):
    if not ok:
        raise SystemExit("FAIL " + description)


def check_crc(label, data, expected):
    actual = zlib.crc32(data)
    require(actual == expected, f"{label} CRC32 {actual:08x} != {expected:08x}")
    print(f"PASS {label} CRC32 {actual:08x}")


def check(data):
    require(len(data) == 0xf80314, "reference length")
    require(data[:16] == bytes.fromhex("999999994444444455555555aaaaaaaa"), "magic")
    require(data[0x180:0x18d] == b"ZXHN H196AV9\0", "model")
    require(data[0x124:0x131] == b"V9.0.0C8_VN1\0", "version")
    for pos in (0x1b8, 0x310):
        check_crc(f"ZTE @{pos:#x}", data[0x114:pos], struct.unpack_from("<I", data, pos)[0])

    ksize, start, kcrc, rsize, root, rcrc = struct.unpack_from("<6I", data, 0x148)
    require(start == 0x334 and 64 < ksize <= root - start, "kernel extent")
    require(root == 0x300314 and root + rsize == len(data), "rootfs extent")
    kernel = data[start:start + ksize]
    check_crc("kernel", kernel, kcrc)
    check_crc("rootfs", data[root:], rcrc)
    magic, hcrc, _, size, load, entry, dcrc = struct.unpack_from(">7I", kernel)
    require(magic == 0x27051956 and size == ksize - 64, "uImage extent")
    require(load == entry == 0x40008000 and kernel[28:32] == bytes((5, 2, 2, 0)), "ARM uImage")
    check_crc("uImage header", kernel[:4] + bytes(4) + kernel[8:64], hcrc)
    check_crc("uImage payload", kernel[64:], dcrc)
    digest = hashlib.sha256(data).hexdigest()
    require(digest == REFERENCE, "reference SHA-256")
    print(f"PASS reference SHA256 {digest}")
    print("Stock package identity only. OEM authentication and installation untested.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    check(parser.parse_args().file.read_bytes())
