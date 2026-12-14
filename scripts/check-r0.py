"""Check an R0 DTB, alone or appended directly to an ARM initramfs zImage."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def check_board(dtb):
    def expect(node, key, expected, fmt="s"):
        actual = subprocess.check_output(
            ["fdtget", "-t", fmt, dtb, node, key], text=True
        ).strip()
        require(actual == expected, f"{node} {key}: {actual!r}, expected {expected!r}")

    expect("/", "compatible", "zte,zxhn-h196a-v9 zte,zx279128s")
    expect("/memory@40000000", "reg", "40000000 8000000", "x")
    expect("/chosen", "stdout-path", "serial0:115200n8")
    expect("/aliases", "serial0", "/soc/serial@94404000")
    expect("/soc/serial@94404000", "status", "okay")
    for cpu in (0, 1):
        expect(f"/cpus/cpu@{cpu}", "compatible", "arm,cortex-a9")
    for node in (
        "spi@94406000", "ethernet@92000000", "mdio@9a101000",
        "pcie@f000000", "pcie@f100000", "usb@9100000", "serial@94405000",
    ):
        expect(f"/soc/{node}", "status", "disabled")
    for index in range(6):
        expect(f"/soc/gpio@{0x94407000 + index * 0x40:x}", "status", "disabled")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--dtb-only", action="store_true")
    args = parser.parse_args()
    data = args.file.read_bytes()
    offset = 0
    if not args.dtb_only:
        require(len(data) >= 48, "Truncated ARM image")
        magic, start, end = struct.unpack_from("<III", data, 36)
        require(magic == 0x016F2818, "Expected an ARM zImage")
        offset = end - start
        require(48 <= offset < len(data), "Invalid zImage extent")
    require(len(data) - offset >= 40, "Missing DTB")
    magic, size = struct.unpack_from(">II", data, offset)
    require(magic == 0xD00DFEED and size == len(data) - offset, "Invalid DTB extent")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "board.dtb"
        path.write_bytes(data[offset:])
        check_board(path)
    print(f"PASS R0 structure: {len(data)} bytes, DTB {size} bytes at {offset:#x}")
    print(f"SHA256 {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
