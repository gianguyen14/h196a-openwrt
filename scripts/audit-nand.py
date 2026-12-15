"""Summarize H196A V9 NAND main-area images. Read-only, no file extraction.

Accept 128 MiB BINs or ZIPs containing them. No MACs, tag contents, device
serials, credentials, full-dump hashes, raw calibration or archive paths in output.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile
import zlib

SIZE = 128 << 20
BLOCK = 128 << 10
BASES = (7 << 20, 32 << 20)
SLOT = 25 << 20
MARKER = bytes.fromhex("33333333cccccccc88888888dddddddd") + b"\xff" * 16
MAGIC = bytes.fromhex("333333336666666699999999cccccccc")
MODEL = b"ZXHN H196AV9\0"
ERASED = b"\xff" * BLOCK


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def le(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def load(path):
    if not zipfile.is_zipfile(path):
        require(path.stat().st_size == SIZE, "expected 128 MiB main-area dump")
        yield path.read_bytes()
        return
    with zipfile.ZipFile(path) as archive:
        bins = [m for m in archive.infolist() if m.filename.lower().endswith(".bin")]
        require(0 < len(bins) <= 16, "expected 1 to 16 BIN files")
        for entry in bins:
            require(entry.file_size == SIZE and not entry.flag_bits & 1,
                    "expected unencrypted 128 MiB main-area dump")
            yield archive.read(entry)  # Checks the ZIP CRC. Never extract member paths.


def kernel_dtb(kernel):
    require(len(kernel) >= 112, "truncated kernel")
    magic, hc, _, length, load, entry, dc = struct.unpack_from(">7I", kernel)
    require(magic == 0x27051956 and length == len(kernel) - 64, "uImage length or magic")
    require(kernel[28:32] == bytes((5, 2, 2, 0)), "expected uncompressed ARM uImage")
    require(load == entry == 0x40008000, "unexpected stock load or entry")
    require(zlib.crc32(kernel[:4] + bytes(4) + kernel[8:64]) == hc, "uImage header CRC")
    require(zlib.crc32(kernel[64:]) == dc, "uImage data CRC")
    magic, start, end = struct.unpack_from("<III", kernel, 100)
    require(magic == 0x016F2818 and 48 <= end - start <= length - 40, "zImage extent")
    tree = kernel[64 + end - start:]
    require(struct.unpack_from(">II", tree) == (0xd00dfeed, len(tree)), "DTB length")
    require(b"zte,zx279128-smp\0" in tree, "unexpected SoC")
    return hashlib.sha256(tree).hexdigest()


def slot(data, base):
    require(data[base:base + 32] == MARKER, "missing slot marker")
    headers = []
    for off in range(base, base + SLOT, BLOCK):
        hdr = data[off:off + 512]
        if hdr[244:260] == MAGIC and hdr[108:121] == MODEL:
            headers.append((off, hdr))
    require(len(headers) == 1, "ambiguous or missing H196A V9 header")
    off, hdr = headers[0]
    require(zlib.crc32(hdr[:164]) == le(hdr, 164), "primary header CRC")
    version = hdr[16:48].split(b"\0", 1)[0]
    require(re.fullmatch(rb"V9\.0\.0C[0-9]{1,4}_VN1", version), "unexpected revision")
    require((le(hdr, 76), le(hdr, 80)) == (BASES[0], SLOT), "unknown slot layout")
    ksize, rsize = le(hdr, 52), le(hdr, 64)
    # Container offsets are not absolute positions on NAND.
    root = base + ((32 + ksize + BLOCK - 1) // BLOCK) * BLOCK
    require(112 <= ksize and 0 < rsize and root + rsize <= off, "out-of-slot extent")
    kernel = data[base + 32:base + 32 + ksize]
    require(zlib.crc32(kernel) == le(hdr, 60), "kernel CRC")
    gap = data[root + rsize:off]
    return {
        "version": version.decode(), "header": hex(off),
        "header_crc2": zlib.crc32(hdr[:508]) == le(hdr, 508),
        "declared_base_matches": le(hdr, 496) == base,
        "dtb_sha256": kernel_dtb(kernel),
        "root_offset": hex(root), "root_length": rsize,
        "root_contiguous_crc": zlib.crc32(data[root:root + rsize]) == le(hdr, 72),
        "gap_after_contiguous_root": off - (root + rsize),
        "uboot_string_in_gap": b"U-Boot 2013.04" in gap,
        "root_starts_squashfs": data[root:root + 4] == b"hsqs",
    }


def compare_roots(data, a, b):
    # Record a single-block discrepancy only if the rest exactly matches a
    # CRC-verified peer and the resulting logical stream matches A's own CRC.
    if (a["version"] != b["version"] or a["root_length"] != b["root_length"]
            or not b["root_contiguous_crc"] or a["root_contiguous_crc"]
            or a["gap_after_contiguous_root"] != BLOCK):
        return None
    ra, rb = (int(s["root_offset"], 16) for s in (a, b))
    size, off = a["root_length"], int(a["header"], 16)
    for rel in range(0, size, BLOCK):
        if data[ra + rel:ra + rel + BLOCK] == data[rb + rel:rb + rel + BLOCK]:
            continue
        stream = data[ra:ra + rel] + data[ra + rel + BLOCK:off]
        if stream == data[rb:rb + size] and zlib.crc32(stream) == le(data, off + 72):
            return hex(ra + rel)
        break
    return None


def inspect(data):
    require(len(data) == SIZE, "unexpected NAND size")
    a, b = [slot(data, base) for base in BASES]
    ah, bh = (int(s["header"], 16) for s in (a, b))
    a_end = int(a["root_offset"], 16) + a["root_length"]
    b_end = int(b["root_offset"], 16) + b["root_length"]
    return {
        "A": a, "B": b,
        "identical_nonempty_gaps": ah > a_end and data[a_end:ah] == data[b_end:bh],
        "same_generation": le(data, ah + 500) == le(data, bh + 500),
        "A_single_block_difference_verified": compare_roots(data, a, b),
        "uboot_2013_04_string": b"U-Boot 2013.04" in data[:1 << 20],
        "tag_record_shape": data[0x10000c:0x10001e] == struct.pack("<4IH", 2, 6, 0, 0, 256),
        "wifi_2g": ("mt7603-marker" if data[0x200000:0x200002] == b"\x03\x76" else
                    "erased" if data[0x200000:0x220000] == ERASED else "other"),
        "wifi_5g_marker": data[0x220000:0x220002] == b"\x63\x76",
        "nonblank_blocks_above_slots": sum(data[i:i + BLOCK] != ERASED
                                          for i in range(BASES[1] + SLOT, SIZE, BLOCK)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dumps", type=Path, nargs="+")
    args = parser.parse_args()
    results = [inspect(d) for path in args.dumps for d in load(path)]
    results.sort(key=lambda row: int(row["A"]["version"].split("C")[1].split("_")[0]))
    print(json.dumps(results, indent=2))
