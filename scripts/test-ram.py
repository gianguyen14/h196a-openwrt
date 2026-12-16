"""Exercise the H196A image validators with synthetic headers and real compiled DTBs."""
import argparse
import io
import lzma
import os
from pathlib import Path
import runpy
import struct
import subprocess
import tarfile
import tempfile
import unittest
import zlib

SCRIPTS = Path(__file__).resolve().parent
CHECK = runpy.run_path(str(SCRIPTS / "check-full.py"))
DEVICE = CHECK["DEVICE"]
ADDR = 0x44008000


def wrap(dtb, address=ADDR, code=b""):
    # Dummy code bytes, never executable on a board.
    payload = bytes(36) + struct.pack("<III", 0x016F2818, 0, 48 + len(code)) + code + dtb
    header = bytearray(64)
    struct.pack_into(">7I4B", header, 0, 0x27051956, 0, 0, len(payload),
                     address, address, zlib.crc32(payload), 5, 2, 2, 0)
    struct.pack_into(">I", header, 4, zlib.crc32(header))
    return bytes(header) + payload


def fixture(path, name=DEVICE, duplicate=False, marker=True, ppe=True):
    prefix = "sysupgrade-" + name
    tag = bytes.fromhex("33333333cccccccc88888888dddddddd") + b"\xff" * 16
    code = lzma.compress(b"hardware flow offload enabled\0hardware flow offload disabled"
                         if ppe else b"no PPE")
    kernel = (tag if marker else bytes(32)) + wrap(args.flash.read_bytes(), 0x40008000, code)
    files = [("CONTROL", ("BOARD=" + name + "\n").encode()),
             ("kernel", kernel), ("root", b"hsqs" + bytes(1020))]
    with tarfile.open(path, "w") as tar:
        folder = tarfile.TarInfo(prefix)
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        for part, data in files + (files[-1:] if duplicate else []):
            info = tarfile.TarInfo(prefix + "/" + part)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


class RamChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dtb = args.ram.read_bytes()
        self.image = wrap(self.dtb)

    def test_both_boards(self):
        CHECK["board"](args.ram, True)
        CHECK["board"](args.flash, False)

    def test_wrong_layout(self):
        with self.assertRaisesRegex(ValueError, "compatible"):
            CHECK["board"](args.ram, False)

    def test_writable_slot(self):
        path = self.tmp / "altered.dtb"
        path.write_bytes(self.dtb)
        subprocess.run(["fdtput", "-d", path, CHECK["PARTS"] + "/partition@700000",
                        "read-only"], check=True)
        with self.assertRaises(subprocess.CalledProcessError):
            CHECK["board"](path, True)

    def test_valid_uimage(self):
        self.assertEqual(CHECK["uimage"](self.image, ADDR), self.dtb)

    def test_damaged_uimage(self):
        for offset in (4, 32, 64, -1):
            broken = bytearray(self.image)
            broken[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "CRC"):
                CHECK["uimage"](broken, ADDR)

    def test_wrong_address(self):
        with self.assertRaisesRegex(ValueError, "address"):
            CHECK["uimage"](self.image, 0x40008000)

    def test_bad_dtb_extent(self):
        with self.assertRaisesRegex(ValueError, "DTB extent"):
            CHECK["uimage"](wrap(self.dtb[:-1]), ADDR)

    def test_truncated_header(self):
        with self.assertRaisesRegex(ValueError, "short"):
            CHECK["uimage"](self.image[:63], ADDR)

    def test_sysupgrade(self):
        path = self.tmp / "upgrade.tar"
        fixture(path)
        dtb, _ = CHECK["sysupgrade"](path)
        self.assertEqual(dtb, args.flash.read_bytes())
        for change in ({"name": "wrong"}, {"duplicate": True}, {"marker": False}, {"ppe": False}):
            fixture(path, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                CHECK["sysupgrade"](path)

    def test_flow_modules(self):
        modules = {"nf_flow_table.ko", "nf_flow_table_inet.ko", "nft_flow_offload.ko"}
        CHECK["check_flow_modules"](modules)
        for missing in modules:
            with self.assertRaisesRegex(ValueError, "missing flow modules"):
                CHECK["check_flow_modules"](modules - {missing})

    def test_ram_report(self):
        # Redirect only the copy under test to dummy procfs and sysfs.
        report = (SCRIPTS / "ram-report.sh").read_text()
        for prefix in ("/proc/", "/sys/"):
            report = report.replace(prefix, str(self.tmp) + prefix)

        def put(path, data):
            path = self.tmp / path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)

        def check(profile, rc):
            result = subprocess.run(["sh", "-c", report, "fixture", profile],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, rc, result.stdout + result.stderr)

        put("proc/device-tree/compatible", "zte,zxhn-h196a-v9\0zte,zx279128s\0")
        put("proc/meminfo", "MemTotal: 120000 kB\n")
        put("proc/mounts", "rootfs / rootfs rw 0 0\n")
        put("sys/devices/system/cpu/online", "0-1")
        check("r0", 0)
        check("full", 1)
        for i, name in enumerate(("bootloader", "tag", "wifi", "usercfg",
                                  "defcfg", "slot_a", "slot_b")):
            for key, value in {"flags": "0x800", "name": name, "size": "1048576",
                               "erasesize": "131072", "bad_blocks": "0"}.items():
                put(f"sys/class/mtd/mtd{i}/{key}", value)
        check("full", 0)
        check("r0", 1)
        put("sys/class/mtd/mtd6/flags", "0xc00")
        check("full", 1)
        put("sys/class/mtd/mtd6/flags", "0x800")
        put("sys/class/mtd/mtd6/name", "slot_a")
        check("full", 1)
        put("proc/device-tree/compatible", "other,board\0")
        check("r0", 1)

    def test_stage_allowlist(self):
        tree = self.tmp / "tree"
        out = tree / "bin/targets/sanechips/generic"
        out.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", tree], check=True)
        subprocess.run(["git", "-C", tree, "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "--allow-empty",
                        "-qm", "fixture"], check=True)
        (tree / ".config").write_text("CONFIG_TEST=y\n")
        (self.tmp / "ram-check.log").write_text("test only\n")
        base = "openwrt-" + DEVICE
        for suffix in ("-initramfs.zImage", "-initramfs.uImage", "-squashfs-factory.bin",
                       "-squashfs-sysupgrade.bin", ".manifest", ".key"):
            (out / (base + suffix)).write_text("synthetic\n")
        for profile, ext in (("full", "uImage"), ("r0", "zImage")):
            dest = self.tmp / profile
            subprocess.run(["bash", SCRIPTS / "stage-ram.sh", tree, profile, dest],
                           env=dict(os.environ, GITHUB_SHA="test", GITHUB_RUN_ID="123",
                                    GITHUB_RUN_ATTEMPT="1", RUNNER_TEMP=str(self.tmp)),
                           check=True, stdout=subprocess.DEVNULL)
            self.assertEqual({p.name for p in dest.iterdir()},
                             {base + "-initramfs." + ext, base + ".manifest",
                              "openwrt.config", "README.txt", "build-hashes.txt",
                              "ram-check.log", "SHA256SUMS"})
            (dest / (base + "-initramfs." + ext)).write_bytes(b"changed")
            result = subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"],
                                    cwd=dest, capture_output=True)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ram", type=Path)
    parser.add_argument("flash", type=Path)
    args = parser.parse_args()
    unittest.main(argv=["test-ram.py"], verbosity=2)
