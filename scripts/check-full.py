"""Verify locally built H196A outputs without accessing a modem or writing flash."""
import argparse
import hashlib
import lzma
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import zlib

DEVICE = "zte_zxhn-h196a-v9"
FLASH = "/soc/spi@94406000/flash@0"
PARTS = FLASH + "/partitions"
SLOTS = {"slot_a": (0x700000, 0x1900000), "slot_b": (0x2000000, 0x1900000)}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def board(path, ram):
    def expect(node, key, value, fmt="s"):
        actual = subprocess.check_output(["fdtget", "-t", fmt, path, node, key],
                                         text=True).strip()
        require(actual == value, f"{node} {key}: {actual!r} != {value!r}")

    expect("/", "compatible", "zte,zxhn-h196a-v9 zte,zx279128s")
    expect("/memory@40000000", "reg", "40000000 8000000", "x")
    expect("/chosen", "stdout-path", "serial0:115200n8")
    for node in ("serial@94404000", "spi@94406000", "pcie@f000000",
                 "pcie@f100000", "ethernet@92000000", "mdio@9a101000"):
        expect("/soc/" + node, "status", "okay")
    ports = "/soc/ethernet@92000000/ethernet-ports/port@"
    for i, label in enumerate(("wan", "lan1", "lan2", "lan3")):
        expect(ports + str(i), "label", label)
        expect(ports + str(i), "status", "okay")
    expect(ports + "4", "status", "disabled")
    layout = {"bootloader": (0, 0x100000), "tag": (0x100000, 0x100000),
              "wifi": (0x200000, 0x100000), "usercfg": (0x300000, 0x200000),
              "defcfg": (0x500000, 0x200000)}
    if ram:
        expect(FLASH, "read-only", "", "x")
        expect(PARTS, "compatible", "fixed-partitions")
        layout.update(SLOTS)
    else:
        expect(PARTS, "compatible", "zte,zx279128s-dualslot-partitions")
        for key, (offset, size) in SLOTS.items():
            expect(PARTS, "zte," + key.replace("_", "-"), f"{offset:x} {size:x}", "x")
    children = subprocess.check_output(["fdtget", "-l", path, PARTS], text=True).split()
    require(len(children) == len(layout), "unexpected partition count")
    for label, (offset, size) in layout.items():
        node = PARTS + f"/partition@{offset:x}"
        expect(node, "label", label)
        expect(node, "reg", f"{offset:x} {size:x}", "x")
        expect(node, "read-only", "", "x")


def uimage(data, addr):
    require(len(data) >= 64 + 48, "short uImage")
    magic, hcrc, _, size, load, entry, crc, os, arch, kind, comp = struct.unpack_from(
        ">7I4B", data)
    require((magic, os, arch, kind, comp) == (0x27051956, 5, 2, 2, 0), "uImage type")
    require(zlib.crc32(data[:4] + bytes(4) + data[8:64]) == hcrc, "uImage header CRC")
    require(load == entry == addr and addr + size <= 0x48000000, "uImage address")
    payload = data[64:]
    require(size == len(payload) and zlib.crc32(payload) == crc, "uImage length or data CRC")
    magic, start, end = struct.unpack_from("<III", payload, 36)
    off = end - start
    require(magic == 0x016F2818 and 48 <= off <= size - 40, "ARM zImage extent")
    require(struct.unpack_from(">II", payload, off) == (0xd00dfeed, size - off), "DTB extent")
    return payload[off:]


def check_ppe(zimage):
    """Look inside the XZ kernel, ignoring magic constants in the ARM stub."""
    magic = b"\xfd7zXZ\0"
    start = 0
    while (pos := zimage.find(magic, start)) >= 0:
        start = pos + len(magic)
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=256 << 20)
        try:
            raw = decoder.decompress(zimage[pos:], max_length=64 << 20)
        except lzma.LZMAError:
            continue
        if decoder.eof and all(b"hardware flow offload " + state in raw
                               for state in (b"enabled", b"disabled")):
            print("PASS built-in PPE enable/disable messages in XZ kernel")
            return
    raise ValueError("missing PPE markers in XZ kernel")


def check_flow_modules(modules):
    required = {"nf_flow_table.ko", "nf_flow_table_inet.ko", "nft_flow_offload.ko"}
    require(required <= modules, f"missing flow modules: {sorted(required - modules)}")
    print("PASS nftables flow offload modules")


def sysupgrade(path):
    with tarfile.open(path, "r:") as tar:
        names = tar.getnames()
        prefix = "sysupgrade-" + DEVICE
        require(len(names) == 4 and set(names) == {prefix, prefix + "/CONTROL",
                prefix + "/kernel", prefix + "/root"}, "unexpected sysupgrade members")

        def read(name, limit):
            info = tar.getmember(prefix + "/" + name)
            require(info.isfile() and 0 < info.size <= limit, "invalid " + name)
            return tar.extractfile(info).read()

        require(read("CONTROL", 1024).strip() == ("BOARD=" + DEVICE).encode(), "CONTROL")
        kernel = read("kernel", 0x400000)
        root = read("root", 0x1900000 - 0x400000 - 4 * 0x20000)
        require(kernel[:32] == bytes.fromhex("33333333cccccccc88888888dddddddd")
                + b"\xff" * 16, "invalid kernel marker")
        require(root[:4] == b"hsqs", "SquashFS magic")
        tree = uimage(kernel[32:], 0x40008000)
        check_ppe(kernel[96:-len(tree)])
        return tree, root


def userspace(tmp, root):
    image, fs = tmp / "root.sqfs", tmp / "root"
    image.write_bytes(root)
    # On unprivileged runners, extracting /dev/console would require mknod.
    # Only unpack the userspace trees under test. Keep every extraction error fatal.
    subprocess.run(["unsquashfs", "-no-xattrs", "-d", fs, image,
                    "bin", "sbin", "etc", "lib", "usr", "www"],
                   check=True, stdout=subprocess.DEVNULL)
    for name in ("bin/busybox", "usr/sbin/dropbear", "usr/sbin/uhttpd", "www/cgi-bin/luci",
                 "etc/board.d/02_network", "lib/upgrade/platform.sh",
                 "lib/firmware/mediatek/mt7663_n9_rebb.bin",
                 "lib/firmware/mediatek/mt7663pr2h_rebb.bin",
                 "lib/firmware/mt7603_e1.bin", "lib/firmware/mt7603_e2.bin"):
        require((fs / name).exists(), "missing " + name)
    modules = {p.name for p in (fs / "lib/modules").rglob("*.ko")}
    check_flow_modules(modules)
    require({"mt7603e.ko", "mt7615e.ko", "mt7615-common.ko", "mt76.ko"} <= modules,
            "radio modules missing")
    busybox = fs / "bin/busybox"
    elf = busybox.read_bytes()
    require(elf[:6] == b"\x7fELF\x01\x01" and struct.unpack_from("<H", elf, 18)[0] == 40
            and struct.unpack_from("<I", elf, 36)[0] & 0x600 == 0x200, "ARM soft-float ABI")
    qemu = ["qemu-arm", "-L", fs, busybox, "sh"]
    subprocess.run(qemu + ["-n", fs / "lib/upgrade/platform.sh"], check=True, timeout=15)
    interfaces = subprocess.check_output(qemu + ["-c", """
        board_name() { echo zte,zxhn-h196a-v9; }
        board_config_update() { :; }
        board_config_flush() { :; }
        ucidef_set_interfaces_lan_wan() { echo "$1|$2"; }
    """ + (fs / "etc/board.d/02_network").read_text().replace(
        ". /lib/functions/uci-defaults.sh", ":")], timeout=15, text=True)
    require(interfaces.strip() == "lan1 lan2 lan3|wan", "board network defaults")
    print("PASS SquashFS, LuCI, radio modules/firmware, ARM soft-float BusyBox under QEMU")
    print("PASS board script with mocked UCI helpers:", interfaces.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out

    def artifact(suffix):
        path, = out.glob("*-" + DEVICE + suffix)
        print(path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
        return path

    ram = artifact("-initramfs.uImage").read_bytes()
    upgrade = artifact("-squashfs-sysupgrade.bin")
    manifest = artifact(".manifest").read_text()
    packages = {line.split()[0] for line in manifest.splitlines() if line.strip()}
    needed = set("luci uhttpd dropbear firewall4 dnsmasq ppp-mod-pppoe kmod-nft-nat kmod-nft-offload "
                 "kmod-mt7603 kmod-mt7615e kmod-mt7663-firmware-ap "
                 "wpad-mesh-mbedtls kmod-batman-adv batctl-default ubi-utils".split())
    require(not needed - packages, f"missing packages: {sorted(needed - packages)}")
    require("wpad-basic-mbedtls" not in packages, "unexpected wpad-basic-mbedtls alongside wpad-mesh-mbedtls")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        dtb = tmp / "board.dtb"
        dtb.write_bytes(uimage(ram, 0x44008000))
        board(dtb, True)
        print("PASS initramfs uImage CRCs, ARM zImage, DTB, seven read-only MTD partitions")
        tree, root = sysupgrade(upgrade)
        dtb.write_bytes(tree)
        board(dtb, False)
        print("PASS sysupgrade tar, kernel CRCs, slot geometry and package manifest")
        userspace(tmp, root)
    print("Hardware boot, RF, packet forwarding and OEM installation remain untested.")


if __name__ == "__main__":
    main()
