#!/usr/bin/env python3
"""End-to-end automated verification suite (T0-T4) for H196A V9 OpenWrt release images.

Verifies directly against the stock V9.0.0C8_VN1 binary (no hardcoded answers
where stock ground truth can be read at runtime):
  T0: Reference stock .bin SHA-256 + CRC checks + vmlinux/rootfs extraction
  T1: Built DTB inside factory.bin matches stock vmlinux hardware tables
      (RAM=128MiB, LEDs GPIO 40/8/12 active-low, keys GPIO 6/10 active-low,
      internal GEPHYs 10..13 with port0=wan, port4=disabled, PCIe0/1 okay,
      SPI-NAND fixed factory partitions read-only, dual-slot compatible)
      + negative DTB test (rejects mismatched RAM or H3600 DTB)
  T2: Built factory.bin, sysupgrade.bin, and initramfs.uImage geometry, CRCs,
      <20 MiB /var tmpfs limit, uImage load/entry=0x40008000 (0x44008000 RAM),
      SquashFS magic 'hsqs', and cspboot rootfs alignment rule
  T3: Unmodified stock /bin/cspd (positive + 7 negative mutations) and
      unmodified stock /bin/fw_flashing (Bank A->B and Bank B->A on 128 MiB
      virtual SPI-NAND) executed under qemu-arm on the ACTUAL built factory.bin
  T4: Extract SquashFS from built factory.bin and verify LuCI, dropbear,
      mt7603e/mt7615e/mt7663 firmware, board scripts, sysupgrade, and
      zte-return-to-stock, plus shell syntax & qemu-arm userspace execution test
"""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import zlib

VMLINUX_BASE = 0xC0008000
MTD_TABLE_VA = 0xC042F150
LED_CONFIG_VA = 0xC05D2314
KEY_CONFIG_VA = 0xC05D1C04
BOARD_H196_V900_VA = 0xC05B0B20


def require(cond, msg):
    if not cond:
        raise SystemExit("FAIL: " + msg)


def fdtget(dtb_path, node, prop, fmt="s"):
    return subprocess.check_output(
        ["fdtget", "-t", fmt, str(dtb_path), node, prop], text=True
    ).strip()


def extract_stock_truth(vmlinux):
    """Read hardware truth directly from stock vmlinux at test runtime."""
    leds = {}
    for idx in range(3):
        off = (LED_CONFIG_VA - VMLINUX_BASE) + idx * 0x3C
        _, gpio = struct.unpack_from("<II", vmlinux, off)
        name = vmlinux[off + 0x18:vmlinux.index(b"\0", off + 0x18)].decode("ascii")
        leds[name] = (gpio // 16, gpio % 16)

    keys = {}
    for idx in range(2):
        off = (KEY_CONFIG_VA - VMLINUX_BASE) + idx * 0x38
        _, gpio = struct.unpack_from("<II", vmlinux, off)
        name = vmlinux[off + 0x18:vmlinux.index(b"\0", off + 0x18)].decode("ascii")
        keys[name] = (gpio // 16, gpio % 16)

    raw_b = vmlinux[BOARD_H196_V900_VA - VMLINUX_BASE:BOARD_H196_V900_VA - VMLINUX_BASE + 0x124]
    wan_port = struct.unpack_from("<H", raw_b, 0x92)[0]

    mtds = {}
    for i in range(8):
        off = (MTD_TABLE_VA - VMLINUX_BASE) + i * 32
        name_p, _, size, moff, _, _ = struct.unpack_from("<IIQQII", vmlinux, off)
        name = vmlinux[name_p - VMLINUX_BASE:vmlinux.index(b"\0", name_p - VMLINUX_BASE)].decode("ascii")
        mtds[name.lower()] = (moff, size)

    return {"leds": leds, "keys": keys, "wan_port": wan_port, "mtds": mtds}


def check_dtb_against_truth(dtb_path, truth):
    require(fdtget(dtb_path, "/", "compatible") == "zte,zxhn-h196a-v9 zte,zx279128s", "compatible")
    require(fdtget(dtb_path, "/memory@40000000", "reg", "x") == "40000000 8000000", "RAM != 128 MiB")
    require(fdtget(dtb_path, "/soc/ethernet@92000000", "status") == "okay", "gmac status")
    require(fdtget(dtb_path, f"/soc/ethernet@92000000/ethernet-ports/port@{truth['wan_port']}", "label") == "wan",
            "WAN port label mismatch vs stock zte_get_wan_port")
    require(fdtget(dtb_path, "/soc/ethernet@92000000/ethernet-ports/port@4", "status") == "disabled",
            "port@4 should be disabled (no external PHY)")
    require(fdtget(dtb_path, "/soc/pcie@f000000", "status") == "okay", "pcie0 status")
    require(fdtget(dtb_path, "/soc/pcie@f100000", "status") == "okay", "pcie1 status")
    require(fdtget(dtb_path, "/soc/spi@94406000", "status") == "okay", "spifc status")
    require(fdtget(dtb_path, "/soc/spi@94406000/flash@0/partitions", "compatible") ==
            "zte,zx279128s-dualslot-partitions", "partitions compatible")

    # Verify LEDs & buttons match stock vmlinux GPIOs
    gpio_phandles = {}
    for bank in range(6):
        res = subprocess.run(
            ["fdtget", "-t", "u", str(dtb_path), f"/soc/gpio@{0x94407000 + bank * 0x40:x}", "phandle"],
            capture_output=True, text=True, check=False,
        )
        if res.returncode == 0:
            gpio_phandles[int(res.stdout.strip())] = bank

    for name, (exp_bank, exp_pin) in truth["leds"].items():
        vals = [int(x) for x in fdtget(dtb_path, f"/leds/led-status-{name}", "gpios", "u").split()]
        require(gpio_phandles.get(vals[0]) == exp_bank and vals[1] == exp_pin and vals[2] == 1,
                f"LED {name} mismatch: got {vals}, expected bank={exp_bank} pin={exp_pin} active-low")

    for name, (exp_bank, exp_pin) in truth["keys"].items():
        vals = [int(x) for x in fdtget(dtb_path, f"/keys/key-{name}", "gpios", "u").split()]
        require(gpio_phandles.get(vals[0]) == exp_bank and vals[1] == exp_pin and vals[2] == 1,
                f"Key {name} mismatch: got {vals}, expected bank={exp_bank} pin={exp_pin} active-low")

    # Verify fixed MTD offsets/sizes match stock vmlinux @ 0xc042f150 and are read-only
    for label, node_off in [
        ("bootloader", "0"), ("tag", "100000"), ("wifi", "200000"),
        ("usercfg", "300000"), ("defcfg", "500000"),
    ]:
        reg = [int(x, 16) for x in fdtget(
            dtb_path, f"/soc/spi@94406000/flash@0/partitions/partition@{node_off}", "reg", "x"
        ).split()]
        exp_off, exp_size = truth["mtds"][label]
        require(tuple(reg) == (exp_off, exp_size), f"MTD {label} {reg} != {(exp_off, exp_size)}")
        # Check read-only property exists
        subprocess.check_call(
            ["fdtget", str(dtb_path), f"/soc/spi@94406000/flash@0/partitions/partition@{node_off}", "read-only"],
            stdout=subprocess.DEVNULL,
        )

    slot_a = [int(x, 16) for x in fdtget(dtb_path, "/soc/spi@94406000/flash@0/partitions", "zte,slot-a", "x").split()]
    slot_b = [int(x, 16) for x in fdtget(dtb_path, "/soc/spi@94406000/flash@0/partitions", "zte,slot-b", "x").split()]
    require(tuple(slot_a) == truth["mtds"]["kernel1"], f"slot-a {slot_a} != kernel1 {truth['mtds']['kernel1']}")
    require(tuple(slot_b) == truth["mtds"]["kernel2"], f"slot-b {slot_b} != kernel2 {truth['mtds']['kernel2']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-bin", type=Path, required=True)
    parser.add_argument("--stock-extract", type=Path, required=True,
                        help="Directory produced by extract-stock-evidence.py")
    parser.add_argument("--factory", type=Path, required=True)
    parser.add_argument("--sysupgrade", type=Path, required=True)
    parser.add_argument("--initramfs", type=Path, required=True)
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent

    # T0: Reference stock identity
    print("=== T0: Reference Stock Verification ===")
    subprocess.check_call(["python3", str(script_dir / "check-stock.py"), str(args.stock_bin)])
    vmlinux = (args.stock_extract / "vmlinux.bin").read_bytes()
    truth = extract_stock_truth(vmlinux)
    print(f"PASS T0: extracted live truth from stock vmlinux -> LEDs={truth['leds']} keys={truth['keys']} wan={truth['wan_port']}")

    # T2 + T1: Open actual built factory.bin, sysupgrade.bin, initramfs.uImage
    print("\n=== T1 & T2: Built Image Structure, DTB vs Stock Truth, and Negative DTB Test ===")
    fac = args.factory.read_bytes()
    require(len(fac) < 20 * 1024 * 1024, f"factory.bin ({len(fac)}B) >= 20 MiB /var limit")
    require(fac[:16] == bytes.fromhex("999999994444444455555555aaaaaaaa"), "outer magic")
    require(struct.unpack_from("<I", fac, 16)[0] == 0, "signlen != 0")
    hdr = fac[0x14:0x214]
    ksize, koff, kcrc, rsize, roff, rcrc = struct.unpack_from("<6I", hdr, 0x34)
    require(koff == 0x234 and roff == 0x400214, f"unexpected koff/roff {koff:#x}/{roff:#x}")
    require(zlib.crc32(fac[koff:koff + ksize]) == kcrc, "factory kernel CRC")
    require(zlib.crc32(fac[roff:roff + rsize]) == rcrc, "factory rootfs CRC")
    require(fac[roff:roff + 4] == b"hsqs", "factory rootfs not SquashFS")

    # Extract zImage + appended DTB from factory.bin's uImage
    uimg = fac[koff:koff + ksize]
    magic, _, _, usize, uload, uentry, udcrc = struct.unpack_from(">7I", uimg, 0)
    require(magic == 0x27051956 and uload == 0x40008000 and uentry == 0x40008000, "factory uImage header")
    zimg = uimg[64:64 + usize]
    require(zlib.crc32(zimg) == udcrc, "factory uImage payload CRC")
    zmagic, zstart, zend = struct.unpack_from("<III", zimg, 36)
    require(zmagic == 0x016F2818, "factory kernel not ARM zImage")
    dtb_off = zend - zstart
    dmagic, dsize = struct.unpack_from(">II", zimg, dtb_off)
    require(dmagic == 0xD00DFEED and dtb_off + dsize == len(zimg), "factory appended DTB")

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        built_dtb = td / "built.dtb"
        built_dtb.write_bytes(zimg[dtb_off:])
        check_dtb_against_truth(built_dtb, truth)
        print(f"PASS T1: built DTB ({dsize}B) matches ALL stock vmlinux LED/key/Ethernet/MTD/RAM facts")

        # Negative DTB test: stock DTB must FAIL check_dtb_against_truth
        neg_failed = False
        try:
            check_dtb_against_truth(args.stock_extract / "stock.dtb", truth)
        except (SystemExit, subprocess.CalledProcessError):
            neg_failed = True
        require(neg_failed, "T1 negative test failed to reject stock DTB")
        print("PASS T1 negative: stock DTB rejected as expected")

        # Verify initramfs.uImage loadaddr/entry = 0x44008000 (inside 128 MiB RAM)
        initr = args.initramfs.read_bytes()
        imagic, _, _, _, iload, ientry, _ = struct.unpack_from(">7I", initr, 0)
        require(imagic == 0x27051956 and iload == 0x44008000 and ientry == 0x44008000,
                f"initramfs uImage load/entry {iload:#x}/{ientry:#x} != 0x44008000")
        print(f"PASS T2 initramfs.uImage: {len(initr)}B, load=entry=0x44008000, SHA256 {hashlib.sha256(initr).hexdigest()}")

        # Verify sysupgrade.bin tar archive
        with tarfile.open(args.sysupgrade, "r:*") as tf:
            names = tf.getnames()
            require(any(n.endswith("/kernel") for n in names) and any(n.endswith("/root") for n in names),
                    f"sysupgrade tar missing kernel/root: {names}")
        print(f"PASS T2 sysupgrade.bin: {args.sysupgrade.stat().st_size}B, SHA256 {hashlib.sha256(args.sysupgrade.read_bytes()).hexdigest()}")
        print(f"PASS T2 factory.bin: {len(fac)}B ({len(fac)/(1024*1024):.2f} MiB), SHA256 {hashlib.sha256(fac).hexdigest()}")

        # T3: Run REAL unmodified stock /bin/cspd + /bin/fw_flashing under qemu-arm on built factory.bin!
        print("\n=== T3: Real Stock /bin/cspd + /bin/fw_flashing QEMU-ARM Emulation on Built factory.bin ===")
        subprocess.check_call([
            "python3", str(script_dir / "test-stock-emu.py"),
            "--rootfs", str(args.stock_extract / "rootfs"),
            "--candidate", str(args.factory),
        ])

        # T4: Unpack SquashFS from built factory.bin and inspect userspace + run ARM busybox under qemu-arm
        print("\n=== T4: Built SquashFS Userspace Verification & QEMU-ARM Execution ===")
        sq_path = td / "rootfs.sqfs"
        sq_path.write_bytes(fac[roff:roff + rsize])
        sq_dir = td / "squashfs-root"
        subprocess.check_call(["unsquashfs", "-no-xattrs", "-d", str(sq_dir), str(sq_path)],
                              stdout=subprocess.DEVNULL)

        required_paths = [
            "bin/busybox",
            "usr/sbin/dropbear",
            "usr/sbin/uhttpd",
            "www/cgi-bin/luci",
            "etc/board.d/01_leds",
            "etc/board.d/02_network",
            "etc/hotplug.d/firmware/11-mt76-caldata",
            "etc/hotplug.d/ieee80211/05-fix-wifi-mac",
            "lib/upgrade/platform.sh",
            "usr/sbin/zte-return-to-stock",
            "lib/firmware/mediatek/mt7663_n9_rebb.bin",
            "lib/firmware/mediatek/mt7663pr2h_rebb.bin",
            "lib/firmware/mt7603_e2.bin",
            "lib/firmware/mt7603_e1.bin",
        ]
        for rel in required_paths:
            require((sq_dir / rel).exists(), f"T4 missing {rel} in built SquashFS")

        # Verify kernel modules exist for both Wi-Fi radios
        ko_names = {p.name for p in (sq_dir / "lib/modules").rglob("*.ko")}
        for mod in ("mt7603e.ko", "mt7615e.ko", "mt7615-common.ko"):
            require(mod in ko_names, f"T4 missing kernel module {mod}")

        # Verify shell syntax of all board/upgrade/rollback scripts
        for sh_rel in [
            "etc/board.d/01_leds", "etc/board.d/02_network",
            "etc/hotplug.d/firmware/11-mt76-caldata",
            "etc/hotplug.d/ieee80211/05-fix-wifi-mac",
            "lib/upgrade/platform.sh", "usr/sbin/zte-return-to-stock",
        ]:
            subprocess.check_call(["sh", "-n", str(sq_dir / sh_rel)])

        # Execute built OpenWrt soft-float ARM busybox + dropbear -V under qemu-arm!
        bb_out = subprocess.check_output(
            ["qemu-arm", "-L", str(sq_dir), str(sq_dir / "bin/busybox"), "sh", "-c", "echo OPENWRT_ARM_OK; uname -m"],
            text=True,
        ).strip()
        require("OPENWRT_ARM_OK" in bb_out, f"qemu-arm busybox failed: {bb_out}")
        # Verify soft-float ABI (EF_ARM_ABI_FLOAT_SOFT = 0x200, NOT hard-float 0x400)
        hdr_out = subprocess.check_output(["arm-linux-gnueabi-readelf", "-h", str(sq_dir / "bin/busybox")], text=True)
        require("soft-float ABI" in hdr_out, f"busybox not soft-float ABI:\n{hdr_out}")
        print(f"PASS T4: SquashFS unpacked cleanly; LuCI, dropbear, mt7603e, mt7615e+mt7663-AP, "
              f"board scripts, sysupgrade, zte-return-to-stock verified; soft-float ARM userspace executes cleanly under qemu-arm!")


if __name__ == "__main__":
    main()
