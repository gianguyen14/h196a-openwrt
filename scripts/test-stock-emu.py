#!/usr/bin/env python3
"""Run unmodified stock H196A V9 /bin/cspd and /bin/fw_flashing under qemu-arm.

Validates a candidate web-upgrade .bin (or a synthetic control image built from
the verified stock binary) across positive and negative cspd verification gates
and both Bank A -> Bank B and Bank B -> Bank A flash writes on a 128 MiB virtual
SPI-NAND image.
"""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib


def require(cond, msg):
    if not cond:
        raise SystemExit("FAIL: " + msg)


def compile_shims(script_dir, work):
    emu_dir = script_dir / "emu"
    for name in ("emu_cspd", "emu_fw_flashing"):
        subprocess.check_call([
            "arm-linux-gnueabi-gcc", "-nostdlib", "-shared", "-fPIC",
            "-Wl,--hash-style=sysv", "-O2", "-Wall", "-Wextra",
            "-o", str(work / f"{name}.so"),
            str(emu_dir / f"{name}.c"),
        ])


def make_verstates(path, running_bank, serial):
    if running_bank == "A":
        cur_addr, cur_hdr, back_hdr = 0x00700000, 0x01680000, 0x02F80000
    else:
        cur_addr, cur_hdr, back_hdr = 0x02000000, 0x02F80000, 0x01680000
    path.write_text(
        f"currentverphyaddr:0x{cur_addr:08x}\n"
        f"curverheader_lowstart:0x00700000\n"
        f"curverheader_lowendstart:0x02000000\n"
        f"curverheader_highstart:0x02000000\n"
        f"curverheader_highendStart:0x03900000\n"
        f"curverheaderaddr:0x{cur_hdr:08x}\n"
        f"backverheaderaddr:0x{back_hdr:08x}\n"
        f"maxversionum:0x{serial:08x}\n"
        f"curUpgradeKey1:0x00000266\n"
        f"curUpgradeKey2:0x00000001\n"
    )


def run_cspd(rootfs, shim, verstates, fw_path):
    res = subprocess.run(
        [
            "qemu-arm", "-L", str(rootfs),
            "-E", f"LD_PRELOAD={shim}",
            "-E", f"EMU_FW_PATH={fw_path}",
            "-E", f"EMU_VERSTATES={verstates}",
            str(rootfs / "bin/cspd"),
        ],
        capture_output=True, text=True, check=False,
    )
    summary = {}
    for line in res.stdout.splitlines():
        if line.startswith("SUMMARY "):
            for tok in line.split()[1:]:
                k, v = tok.split("=")
                summary[k] = int(v)
    require(bool(summary), f"no SUMMARY from cspd for {fw_path.name}: {res.stdout} {res.stderr}")
    return summary


def run_fw_flashing(rootfs, shim, verstates, nand_path, fw_path):
    res = subprocess.run(
        [
            "qemu-arm", "-L", str(rootfs),
            "-E", f"LD_PRELOAD={shim}",
            "-E", f"EMU_NAND_FILE={nand_path}",
            "-E", f"EMU_VERSTATES={verstates}",
            str(rootfs / "bin/fw_flashing"),
            "-d", "0", "-r", "1", "-p", "cspd.cspd.upgrade_mgr", "-f", str(fw_path),
        ],
        capture_output=True, text=True, check=False,
    )
    require(
        "CheckFile success!" in res.stdout
        and "Check fw_header success!" in res.stdout
        and "==========fw_flashing success==========" in res.stdout,
        f"fw_flashing missing success markers (rc={res.returncode}): {res.stdout} {res.stderr}",
    )
    return res.stdout


def mutate_unsigned(base_img, version=None, key1=None, flip_offset=None):
    img = bytearray(base_img)
    prefix_len = struct.unpack_from("<I", img, 16)[0]
    require(prefix_len == 0, "expected unsigned (signlen=0) candidate image")
    hdr = bytearray(img[0x14:0x214])
    if version is not None:
        hdr[0x10:0x30] = b"\x00" * 32
        vb = version.encode("ascii")
        hdr[0x10:0x10 + len(vb)] = vb
    if key1 is not None:
        struct.pack_into("<I", hdr, 0x08, key1)
    if version is not None or key1 is not None:
        struct.pack_into("<I", hdr, 0xA4, zlib.crc32(hdr[:0xA4]))
        struct.pack_into("<I", hdr, 0x1FC, zlib.crc32(hdr[:0x1FC]))
        img[0x14:0x214] = hdr
    if flip_offset is not None:
        img[flip_offset] ^= 1
    return bytes(img)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rootfs", type=Path, required=True,
                        help="Extracted stock rootfs directory (from extract-stock-evidence.py)")
    parser.add_argument("--candidate", type=Path, required=True,
                        help="Unsigned (signlen=0) factory .bin candidate to validate")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    cand_bytes = args.candidate.read_bytes()
    require(len(cand_bytes) <= 20 * 1024 * 1024,
            f"candidate ({len(cand_bytes)} bytes) exceeds H196A /var 20 MiB tmpfs limit")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        compile_shims(script_dir, work)
        vs_a = work / "verstates_A.txt"
        vs_b = work / "verstates_B.txt"
        make_verstates(vs_a, "A", 5)
        make_verstates(vs_b, "B", 6)

        # 1. Positive cspd test
        s = run_cspd(args.rootfs, work / "emu_cspd.so", vs_a, args.candidate)
        print(f"PASS cspd positive ({args.candidate.name}): {s}")
        require(all(v == 0 for v in s.values()), f"expected all zeros, got {s}")

        # 2. Negative cspd regression tests
        hdr = cand_bytes[0x14:0x214]
        koff = struct.unpack_from("<I", hdr, 0x38)[0]
        roff = struct.unpack_from("<I", hdr, 0x44)[0]
        negatives = [
            ("same_version", mutate_unsigned(cand_bytes, version="V9.0.0C8_VN1"), "downUpgradeCheck", 11),
            ("wrong_key1", mutate_unsigned(cand_bytes, key1=0x1234), "UpgradeCheckFirmware", 10),
            ("bad_crc1", mutate_unsigned(cand_bytes, flip_offset=0x14 + 0xA4), "UpgradeCheckFirmware", 8),
            ("bad_crc2", mutate_unsigned(cand_bytes, flip_offset=0x14 + 0x1FC), "NandFlashHeader_Check", 8),
            ("bad_kernel", mutate_unsigned(cand_bytes, flip_offset=koff + 64), "UpgradeCheckFirmware", 8),
            ("bad_rootfs", mutate_unsigned(cand_bytes, flip_offset=roff + 64), "UpgradeCheckFirmware", 8),
            ("bad_magic", mutate_unsigned(cand_bytes, flip_offset=0), "VerifySign", 8),
        ]
        for label, blob, field, expected in negatives:
            p = work / f"neg_{label}.bin"
            p.write_bytes(blob)
            ns = run_cspd(args.rootfs, work / "emu_cspd.so", vs_a, p)
            require(ns[field] == expected, f"negative {label}: {field}={ns[field]} != {expected} ({ns})")
            print(f"PASS cspd negative ({label:12s}): {field}={ns[field]} UpgradeCheckFirmware={ns['UpgradeCheckFirmware']}")

        # 3. Real fw_flashing emulation on 128 MiB virtual NAND: Bank A -> Bank B and Bank B -> Bank A
        # Stock /bin/fw_flashing uses a 128-byte fixed path buffer (on router: /var/tmp/upgrade.bin),
        # so stage a short symlink inside work/ to avoid host path-length truncation.
        cand_short = work / "upgrade.bin"
        cand_short.symlink_to(args.candidate.resolve())
        body = cand_bytes[0x214:]
        for direction, vs, sentinel, dst_start, dst_end, exp_serial in [
            ("A->B", vs_a, b"\xAA", 0x02000000, 0x03900000, 6),
            ("B->A", vs_b, b"\x55", 0x00700000, 0x02000000, 7),
        ]:
            nand = work / f"nand_{direction.replace('->', '_')}.bin"
            nand.write_bytes(sentinel * 0x08000000)
            run_fw_flashing(args.rootfs, work / "emu_fw_flashing.so", vs, nand, cand_short)
            raw = nand.read_bytes()
            require(raw[:dst_start] == sentinel * dst_start, f"{direction}: lower protected NAND modified")
            require(raw[dst_end:] == sentinel * (0x08000000 - dst_end), f"{direction}: upper protected NAND modified")
            require(raw[dst_start:dst_start + len(body)] == body, f"{direction}: body mismatch")
            hdr_off = dst_start + len(body)
            vh = raw[hdr_off:hdr_off + 512]
            slot_start, serial, is_new, crc2 = struct.unpack_from("<4I", vh, 0x1F0)
            require(slot_start == dst_start and serial == exp_serial and is_new == 1
                    and crc2 == zlib.crc32(vh[:0x1FC]), f"{direction}: bad written version header")
            print(f"PASS fw_flashing {direction}: body @ {dst_start:#x} ({len(body)}B), "
                  f"header @ {hdr_off:#x} (serial={serial}, crc2={crc2:#010x}), protected regions untouched")


if __name__ == "__main__":
    main()
