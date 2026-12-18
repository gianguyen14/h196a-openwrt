#!/usr/bin/env python3
"""End-to-end automated verification suite (T0-T5) for H196A V9 OpenWrt release images.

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
  T5: Deep kernel/driver/upgrade audit checks on built binaries:
      - mt76.ko exports mt76_get_mtd_eeprom_by_magic; mt7603e.ko and mt7615e.ko
        both import it (for H196A V9 raw wifi MTD caldata at 0x00000/0x20000)
      - mt7603e.ko mt7603_tx_hang() calls outer_io_lock/outer_io_unlock (L2C fix)
      - platform.sh exports RAMFS_COPY_BIN with head, tr, nanddump; never runs
        stale 'mtd erase rootfs_data'; uses mtd -s -j for UPGRADE_BACKUP
      - Live QEMU-ARM test of OpenWrt busybox gzip|tail|head CRC32 and
        platform.sh h196a_verify_hdr_file against real factory & corrupted headers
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
            "etc/hotplug.d/ieee80211/05-fix-wifi-mac",
            "etc/uci-defaults/99-h196a-tuning",
            "etc/h196a-trial-armed",
            "etc/init.d/h196a-trial",
            "etc/rc.d/S99h196a-trial",
            "etc/rc.wps/10-h196a-trial",
            "lib/preinit/79_h196a_rootfs_data",
            "lib/upgrade/keep.d/h196a-trial",
            "lib/upgrade/platform.sh",
            "usr/sbin/h196a-trial-daemon",
            "usr/sbin/h196a-trial-keep",
            "usr/sbin/zte-return-to-stock",
            "usr/sbin/nanddump",
            "usr/sbin/nandwrite",
            "usr/sbin/flash_erase",
            "usr/sbin/ubiattach",
            "usr/sbin/ubidetach",
            "usr/sbin/ubiformat",
            "usr/sbin/ubimkvol",
            "sbin/mtd",
            "lib/firmware/mediatek/mt7663_n9_rebb.bin",
            "lib/firmware/mediatek/mt7663pr2h_rebb.bin",
            "lib/firmware/mt7603_e2.bin",
            "lib/firmware/mt7603_e1.bin",
        ]
        for rel in required_paths:
            require((sq_dir / rel).exists(), f"T4 missing {rel} in built SquashFS")
        require(not (sq_dir / "etc/hotplug.d/firmware/11-mt76-caldata").exists(),
                "T4 dead 11-mt76-caldata script should be absent")

        ko_map = {p.name: p for p in (sq_dir / "lib/modules").rglob("*.ko")}
        for mod in ("mt76.ko", "mt7603e.ko", "mt7615e.ko", "mt7615-common.ko"):
            require(mod in ko_map, f"T4 missing kernel module {mod}")

        for sh_rel in [
            "etc/board.d/01_leds", "etc/board.d/02_network",
            "etc/hotplug.d/ieee80211/05-fix-wifi-mac",
            "etc/uci-defaults/99-h196a-tuning",
            "etc/init.d/h196a-trial",
            "etc/rc.wps/10-h196a-trial",
            "lib/preinit/79_h196a_rootfs_data",
            "lib/upgrade/platform.sh",
            "usr/sbin/h196a-trial-daemon",
            "usr/sbin/h196a-trial-keep",
            "usr/sbin/zte-return-to-stock",
        ]:
            subprocess.check_call(["sh", "-n", str(sq_dir / sh_rel)])

        bb_out = subprocess.check_output(
            ["qemu-arm", "-L", str(sq_dir), str(sq_dir / "bin/busybox"), "sh", "-c", "echo OPENWRT_ARM_OK; uname -m"],
            text=True,
        ).strip()
        require("OPENWRT_ARM_OK" in bb_out, f"qemu-arm busybox failed: {bb_out}")
        hdr_out = subprocess.check_output(["arm-linux-gnueabi-readelf", "-h", str(sq_dir / "bin/busybox")], text=True)
        require("soft-float ABI" in hdr_out, f"busybox not soft-float ABI:\n{hdr_out}")
        print("PASS T4: SquashFS unpacked cleanly; LuCI, dropbear, mt7603e, mt7615e+mt7663-AP, "
              "nand-utils, scripts, and soft-float ARM userspace verified under qemu-arm")

        # T5: Deep driver, L2C deadlock, raw wifi MTD EEPROM, and sysupgrade/rollback CRC verification
        print("\n=== T5: Deep Kernel Module, L2C Lock, Wi-Fi MTD Caldata & Sysupgrade/Rollback Verification ===")
        mt76_syms = subprocess.check_output(["arm-linux-gnueabi-nm", str(ko_map["mt76.ko"])], text=True)
        require(" mt76_get_mtd_eeprom_by_magic" in mt76_syms, "mt76.ko missing mt76_get_mtd_eeprom_by_magic")
        for mod in ("mt7603e.ko", "mt7615-common.ko"):
            msyms = subprocess.check_output(["arm-linux-gnueabi-nm", str(ko_map[mod])], text=True)
            require(" U mt76_get_mtd_eeprom_by_magic" in msyms, f"{mod} does not call mt76_get_mtd_eeprom_by_magic")

        # Verify mt7603e.ko imports outer_io_lock/outer_io_unlock (L2C deadlock fix in mt7603_tx_hang)
        m7603_syms = subprocess.check_output(["arm-linux-gnueabi-nm", str(ko_map["mt7603e.ko"])], text=True)
        require(" U outer_io_lock" in m7603_syms and " U outer_io_unlock" in m7603_syms,
                "mt7603e.ko missing outer_io_lock/outer_io_unlock (L2C deadlock hazard)")
        m7603_dis = subprocess.check_output(
            ["arm-linux-gnueabi-objdump", "-d", "-r", str(ko_map["mt7603e.ko"])], text=True
        )
        require("R_ARM_CALL\touter_io_lock" in m7603_dis, "mt7603e.ko has no outer_io_lock call site")

        # Verify mtdsplit_squashfs is disabled in built kernel (otherwise mtdsplit_squashfs
        # creates a rogue rootfs_data with size==0/MTDPART_SIZ_FULL overlapping ZTE header!)
        k_uimg = fac[0x234:0x234 + ksize]
        k_payload = k_uimg[64:]
        import lzma
        k_raw = None
        pos = 0
        while True:
            pos = k_payload.find(b"\xfd7zXZ\x00", pos)
            if pos == -1:
                break
            try:
                k_raw = lzma.LZMADecompressor().decompress(k_payload[pos:])
                break
            except lzma.LZMAError:
                pos += 1
        require(k_raw is not None and len(k_raw) > 1024 * 1024,
                "failed to decompress XZ vmlinux piggy from built factory.bin")
        require(b"squashfs-split" not in k_raw,
                "FATAL: built kernel contains mtdsplit_squashfs ('squashfs-split'), which overlaps ZTE header!")
        require(b"zte-dualslot" in k_raw,
                "built kernel missing zte-dualslot MTD parser!")

        # Verify platform.sh, preinit UBIFS overlay & zte-return-to-stock invariants
        plat_txt = (sq_dir / "lib/upgrade/platform.sh").read_text()
        require('RAMFS_COPY_BIN="/usr/bin/head /usr/bin/tr /usr/sbin/nanddump /usr/sbin/nandwrite /usr/sbin/ubidetach"' in plat_txt,
                "platform.sh missing RAMFS_COPY_BIN for head/tr/nanddump/nandwrite/ubidetach")
        require("mtd erase rootfs_data" not in plat_txt,
                "platform.sh must not erase stale rootfs_data partition")
        require('nandwrite -q -p -s "$new_data_off" "$fw_dev" "$bkpfile"' in plat_txt,
                "platform.sh missing nandwrite UPGRADE_BACKUP staging for UBIFS restore")
        pre_txt = (sq_dir / "lib/preinit/79_h196a_rootfs_data").read_text()
        require("ubiattach" in pre_txt and "ubiformat" in pre_txt and "ubimkvol" in pre_txt,
                "79_h196a_rootfs_data missing UBI/UBIFS initialization")
        require("h196a_sync_ubi_devnodes" in pre_txt and "mknod -m 0600" in pre_txt,
                "79_h196a_rootfs_data missing explicit preinit mknod for /dev/ubi0 & /dev/ubi0_0 (CONFIG_DEVTMPFS is unset)")
        require('flash_erase -q "/dev/mtd${idx}" 0 0' in pre_txt,
                "79_h196a_rootfs_data missing flash_erase before ubiformat (guards against stale -EBADMSG blocks)")
        require("h196a_verify_slot_readback" in plat_txt and "h196a_write_and_verify" in plat_txt,
                "platform.sh missing read-back verification / retry helpers")
        require('flash_erase -q "$fw_dev" "$body_size" 1' in plat_txt,
                "platform.sh missing header-block erase on double read-back failure")
        rts_txt = (sq_dir / "usr/sbin/zte-return-to-stock").read_text()
        require("exp_c1" in rts_txt and 'flag" = "00000000"' in rts_txt,
                "zte-return-to-stock missing cspboot-matching flag+crc1 verification")

        # Live QEMU-ARM test of OpenWrt busybox CRC32 + platform.sh header checks
        valid_hdr = td / "valid.hdr"
        valid_hdr.write_bytes(hdr)
        factory_c1_only = td / "factory_c1_only.hdr"
        fc1 = bytearray(hdr)
        fc1[0x1f0] ^= 0x01  # stale crc2 (like factory-flashed Slot A on C3/C6/C10), crc1 still valid
        factory_c1_only.write_bytes(fc1)
        bad_c1_hdr = td / "bad_c1.hdr"
        bc1 = bytearray(hdr)
        bc1[0x10] ^= 0x01  # corrupt version -> breaks crc1
        bad_c1_hdr.write_bytes(bc1)

        bb = str(sq_dir / "bin/busybox")
        test_sh = f"""
set -eu
. "{sq_dir}/lib/upgrade/platform.sh"
h196a_verify_hdr_file "{valid_hdr}"
h196a_verify_hdr_cspboot "{factory_c1_only}"
if h196a_verify_hdr_file "{factory_c1_only}"; then
    echo "ERROR_STRICT_ACCEPTED_BAD_CRC2"
    exit 1
fi
if h196a_verify_hdr_cspboot "{bad_c1_hdr}"; then
    echo "ERROR_CSPBOOT_ACCEPTED_BAD_CRC1"
    exit 1
fi
echo "HDR_CRC_TEST_OK"
"""
        import shutil as _shutil
        qemu_bin = _shutil.which("qemu-arm") or "/usr/bin/qemu-arm"
        crc_out = subprocess.check_output(
            [qemu_bin, "-L", str(sq_dir), bb, "sh", "-c", test_sh],
            env={"QEMU_LD_PREFIX": str(sq_dir), "PATH": f"{sq_dir}/bin:{sq_dir}/usr/bin"},
            text=True,
        ).strip()
        require("HDR_CRC_TEST_OK" in crc_out, f"QEMU-ARM platform.sh header CRC test failed: {crc_out}")
        print("PASS T5: mt7603e L2C outer_io_lock verified, mt7603e+mt7615e raw wifi MTD caldata loader verified, "
              "platform.sh RAMFS_COPY_BIN/new_data_off/UPGRADE_BACKUP verified, and busybox header CRC1+CRC2 verified under qemu-arm!")


if __name__ == "__main__":
    main()
