#!/usr/bin/env python3
"""Offline read-only forensics for ZTE ZXHN H196A V9 (V9.0.0C8_VN1) stock firmware.

Reads the verified local stock .bin, extracts vmlinux and stock DTB, derives the
rootfs AES-128-ECB key directly from vmlinux (without hardcoding vendor blobs in
the repo), decrypts and validates all JFFS2 CRCs, and extracts hardware tables
(MTD layout, LEDs, buttons, Ethernet port map, and base Wi-Fi EEPROM hashes).
"""
import argparse
import collections
import ctypes
import ctypes.util
import hashlib
import os
from pathlib import Path
import shutil
import struct
import zlib

REFERENCE_SHA256 = "7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b"
VMLINUX_BASE = 0xC0008000
VMLINUX_KEY_VA = 0xC04FDB58
MTD_TABLE_VA = 0xC042F150
BOARD_H196_V900_VA = 0xC05B0B20
BOARD_H196_V910_VA = 0xC05B18D0
LED_CONFIG_VA = 0xC05D2314
KEY_CONFIG_VA = 0xC05D1C04


def require(cond, msg):
    if not cond:
        raise SystemExit("FAIL: " + msg)


def cstr(buf, off):
    end = buf.index(b"\0", off)
    return buf[off:end].decode("latin1", "replace")


def aes_128_ecb_decrypt(key, data):
    libname = ctypes.util.find_library("crypto")
    require(libname is not None, "OpenSSL libcrypto is required")
    lib = ctypes.CDLL(libname)
    lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
    lib.EVP_aes_128_ecb.restype = ctypes.c_void_p
    lib.EVP_DecryptInit_ex.argtypes = [ctypes.c_void_p] * 5
    lib.EVP_CIPHER_CTX_set_padding.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.EVP_DecryptUpdate.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int),
        ctypes.c_void_p, ctypes.c_int,
    ]
    lib.EVP_DecryptFinal_ex.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int),
    ]
    lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
    ctx = lib.EVP_CIPHER_CTX_new()
    require(bool(ctx), "EVP_CIPHER_CTX_new failed")
    try:
        require(lib.EVP_DecryptInit_ex(ctx, lib.EVP_aes_128_ecb(), None, key, None) == 1, "init")
        require(lib.EVP_CIPHER_CTX_set_padding(ctx, 0) == 1, "set_padding")
        out = ctypes.create_string_buffer(len(data) + 16)
        olen = ctypes.c_int()
        require(lib.EVP_DecryptUpdate(ctx, out, ctypes.byref(olen), data, len(data)) == 1, "update")
        tail = ctypes.create_string_buffer(16)
        tlen = ctypes.c_int()
        require(lib.EVP_DecryptFinal_ex(ctx, tail, ctypes.byref(tlen)) == 1, "final")
        return out.raw[:olen.value] + tail.raw[:tlen.value]
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def jffs2_crc(data):
    return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF


def rtime_decompress(src, dstlen):
    out = bytearray()
    positions = [0] * 256
    i = 0
    while len(out) < dstlen and i < len(src):
        val = src[i]
        i += 1
        out.append(val)
        repeat = src[i]
        i += 1
        backoffs = positions[val]
        positions[val] = len(out)
        if repeat:
            if backoffs + repeat >= len(out):
                for _ in range(repeat):
                    out.append(out[backoffs])
                    backoffs += 1
            else:
                out.extend(out[backoffs:backoffs + repeat])
    return bytes(out[:dstlen])


def extract_jffs2(plain, root_dir):
    directories = {}
    inodes = collections.defaultdict(list)
    modes = {}
    counts = collections.Counter()
    pos = 0
    n = len(plain)
    while pos + 12 <= n:
        if plain[pos:pos + 2] != b"\x85\x19":
            pos += 4
            continue
        _, kind, size, hcrc = struct.unpack_from("<HHII", plain, pos)
        require(size >= 12 and pos + size <= n, f"bad JFFS2 node size at {pos:#x}")
        require(jffs2_crc(plain[pos:pos + 8]) == hcrc, f"JFFS2 hdr CRC mismatch at {pos:#x}")
        node = plain[pos:pos + size]
        if kind == 0xE001:
            parent, ver, ino, _, nsize, dtype = struct.unpack_from("<IIIIBB", node, 12)
            ncrc, name_crc = struct.unpack_from("<II", node, 32)
            name = node[40:40 + nsize]
            require(jffs2_crc(node[:32]) == ncrc and jffs2_crc(name) == name_crc, "dirent CRC")
            prev = directories.get((parent, name))
            if prev is None or ver > prev[0]:
                directories[(parent, name)] = (ver, ino, dtype)
            counts["dirent"] += 1
        elif kind == 0xE002:
            ino, ver, mode = struct.unpack_from("<III", node, 12)
            isize = struct.unpack_from("<I", node, 28)[0]
            foff, csize, dsize = struct.unpack_from("<III", node, 44)
            compr = node[56]
            dcrc, ncrc = struct.unpack_from("<II", node, 60)
            cdata = node[68:68 + csize]
            require(jffs2_crc(node[:60]) == ncrc and jffs2_crc(cdata) == dcrc, "inode CRC")
            inodes[ino].append((ver, isize, foff, dsize, compr, cdata))
            if ino not in modes or ver > modes[ino][0]:
                modes[ino] = (ver, mode, isize)
            counts["inode"] += 1
        pos += (size + 3) & ~3

    if root_dir is not None:
        if root_dir.exists():
            shutil.rmtree(root_dir)
        root_dir.mkdir(parents=True)
        paths = {1: ""}
        dtypes = {1: 4}
        for _ in range(40):
            changed = False
            for (parent, name), (_, ino, dtype) in directories.items():
                if parent in paths and ino and ino not in paths:
                    paths[ino] = paths[parent] + "/" + name.decode("latin1")
                    dtypes[ino] = dtype
                    changed = True
            if not changed:
                break
        for ino, rel in sorted(paths.items(), key=lambda x: x[1]):
            if ino == 1:
                continue
            target = root_dir / rel.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            dt = dtypes.get(ino, 0)
            mode = modes[ino][1] if ino in modes else 0
            if dt == 4 or (mode & 0o170000) == 0o040000:
                target.mkdir(parents=True, exist_ok=True)
            else:
                frags = sorted(inodes.get(ino, []), key=lambda x: x[0])
                isize = modes[ino][2] if ino in modes else 0
                buf = bytearray(isize)
                for _, _, foff, dsize, compr, cdata in frags:
                    if compr == 0:
                        dec = cdata
                    elif compr == 1:
                        dec = b"\x00" * dsize
                    elif compr == 2:
                        dec = rtime_decompress(cdata, dsize)
                    elif compr == 6:
                        dec = zlib.decompress(cdata)
                    else:
                        raise SystemExit(f"Unsupported JFFS2 compression {compr}")
                    buf[foff:foff + len(dec)] = dec
                if dt == 10 or (mode & 0o170000) == 0o120000:
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(buf.decode("latin1"), target)
                elif dt == 8 or (mode & 0o170000) == 0o100000:
                    target.write_bytes(bytes(buf))
                    target.chmod(mode & 0o777)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_bin", type=Path)
    parser.add_argument("--extract-dir", type=Path, default=None,
                        help="Optional private output directory outside the git repo")
    args = parser.parse_args()

    data = args.stock_bin.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    require(digest == REFERENCE_SHA256, f"unexpected SHA-256 {digest}")
    print(f"PASS stock SHA256 {digest}")

    prefix_len = struct.unpack_from("<I", data, 16)[0]
    hdr_off = 20 + prefix_len
    hdr = data[hdr_off:hdr_off + 512]
    ksize, koff, _, rsize, roff, _ = struct.unpack_from("<6I", hdr, 0x34)
    key1, key2 = struct.unpack_from("<II", hdr, 0x08)
    print(f"Header: prefix_len={prefix_len:#x} key1={key1:#x} key2={key2:#x} "
          f"version={cstr(hdr, 0x10)!r} product={cstr(hdr, 0x6c)!r}")

    zimage_dtb = data[koff + 64:koff + ksize]
    gz_off = zimage_dtb.index(b"\x1f\x8b\x08")
    vmlinux = zlib.decompressobj(31).decompress(zimage_dtb[gz_off:])
    print(f"PASS vmlinux: {len(vmlinux)} bytes SHA256 {hashlib.sha256(vmlinux).hexdigest()}")

    _, zstart, zend = struct.unpack_from("<III", zimage_dtb, 36)
    dtb_off = zend - zstart
    dtb_magic, dtb_size = struct.unpack_from(">II", zimage_dtb, dtb_off)
    require(dtb_magic == 0xD00DFEED, "missing appended DTB")
    dtb = zimage_dtb[dtb_off:dtb_off + dtb_size]
    print(f"PASS stock DTB: {len(dtb)} bytes SHA256 {hashlib.sha256(dtb).hexdigest()}")

    print("\n--- Stock MTD Partition Table (vmlinux @ 0xc042f150) ---")
    for i in range(9):
        off = (MTD_TABLE_VA - VMLINUX_BASE) + i * 32
        name_p, _, size, moff, flags, _ = struct.unpack_from("<IIQQII", vmlinux, off)
        name = cstr(vmlinux, name_p - VMLINUX_BASE)
        print(f"  mtd{i}: {name:12s} offset={moff:#010x} size={size:#010x} ({size / (1024*1024):6.2f} MiB)")

    print("\n--- Stock Board Ethernet & GPIO Evidence (vmlinux) ---")
    for label, va in [("h196q V9.0.0", BOARD_H196_V900_VA), ("h196q V9.1.0", BOARD_H196_V910_VA)]:
        raw = vmlinux[va - VMLINUX_BASE : va - VMLINUX_BASE + 0x124]
        bid, bn_p, hv_p = struct.unpack_from("<III", raw, 0x20)
        p_cnt = struct.unpack_from("<I", raw, 0x88)[0]
        wan = struct.unpack_from("<H", raw, 0x92)[0]
        idxs = [struct.unpack_from("<H", raw, 0x8C + j * 12 + 6)[0] for j in range(p_cnt)]
        print(f"  {label}: id={bid} name={cstr(vmlinux, bn_p - VMLINUX_BASE)!r} "
              f"hw={cstr(vmlinux, hv_p - VMLINUX_BASE)!r} ports={p_cnt} idxs={idxs} wan={wan}")

    print("  LEDs (active-low via 0xc03da2ec=0/0xc03da2e4=1):")
    for idx in range(3):
        off = (LED_CONFIG_VA - VMLINUX_BASE) + idx * 0x3C
        lid, gpio, _, on_fn, off_fn = struct.unpack_from("<5I", vmlinux, off)
        name = cstr(vmlinux, off + 0x18)
        print(f"    {name:6s}: id={lid} gpio={gpio} (gpio{gpio // 16} pin {gpio % 16}) on={on_fn:#x} off={off_fn:#x}")

    print("  Buttons (active-low via 0xc03da2d0):")
    for idx in range(2):
        off = (KEY_CONFIG_VA - VMLINUX_BASE) + idx * 0x38
        kid, gpio = struct.unpack_from("<II", vmlinux, off)
        name = cstr(vmlinux, off + 0x18)
        print(f"    {name:6s}: id={kid} gpio={gpio} (gpio{gpio // 16} pin {gpio % 16})")

    # Derive AES-128-ECB key from vmlinux without printing plaintext key
    key = vmlinux[VMLINUX_KEY_VA - VMLINUX_BASE : VMLINUX_KEY_VA - VMLINUX_BASE + 16]
    plain = aes_128_ecb_decrypt(key, data[roff:roff + rsize])
    require(plain[:2] == b"\x85\x19", "decrypted rootfs does not start with JFFS2 magic")
    print(f"\nPASS decrypted rootfs JFFS2: {len(plain)} bytes SHA256 {hashlib.sha256(plain).hexdigest()}")

    root_dir = (args.extract_dir / "rootfs") if args.extract_dir else None
    if args.extract_dir:
        args.extract_dir.mkdir(parents=True, exist_ok=True)
        (args.extract_dir / "vmlinux.bin").write_bytes(vmlinux)
        (args.extract_dir / "stock.dtb").write_bytes(dtb)
        (args.extract_dir / "rootfs.jffs2").write_bytes(plain)
    counts = extract_jffs2(plain, root_dir)
    print(f"PASS JFFS2 CRC verification: {dict(counts)}")

    if root_dir:
        for rel in [
            "etc/Wireless/MT7603e/MT7603E_EEPROM.bin",
            "etc/Wireless/MT7613E/MT7613E_EEPROM.bin",
        ]:
            p = root_dir / rel
            b = p.read_bytes()
            print(f"PASS {rel}: {len(b)} bytes chip_id={b[1]:02x}{b[0]:02x} SHA256 {hashlib.sha256(b).hexdigest()}")


if __name__ == "__main__":
    main()
