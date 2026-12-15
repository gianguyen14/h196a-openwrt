"""Run the actual C slot detector with a read-only, memory-backed MTD shim."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "target/files/drivers/mtd/parsers/zte_dualslot.c"
AUDIT = runpy.run_path(str(ROOT / "scripts/audit-nand.py"))

# Use the kernel's raw CRC32 convention (no implicit initial/final complement).
PRE = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <assert.h>

typedef uint32_t u32, __le32;
typedef uint64_t u64;
typedef uint8_t u8;
struct mtd_info { u64 size; u32 erasesize; const u8 *bytes; };
#define ALIGN(n, a) (((n) + (u64)(a) - 1) & ~((u64)(a) - 1))
#define kmalloc(n, flags) malloc(n)
#define kfree free
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "This test requires a little-endian host."
#endif
#define le32_to_cpu(v) (v)
static u32 le32_to_cpup(const void *p) {
    u32 value;
    memcpy(&value, p, 4);
    return value;
}
static u32 crc32(u32 crc, const u8 *buf, size_t len) {
    while (len--) {
        crc ^= *buf++;
        for (int i = 0; i < 8; ++i)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0);
    }
    return crc;
}
static int mtd_block_isbad(struct mtd_info *m, u64 pos) {
    assert(pos < m->size);
    return 0; /* No OOB in these dumps. No inference about physical blocks. */
}
static int mtd_read(struct mtd_info *m, u64 pos, size_t len, size_t *ret, u8 *buf) {
    assert(pos <= m->size && len <= m->size - pos);
    memcpy(buf, m->bytes + pos, len);
    *ret = len;
    return 0;
}
"""
POST = r"""
int main(void) {
    const size_t size = 128U << 20;
    u8 *bytes = malloc(size);
    assert(bytes && fread(bytes, 1, size, stdin) == size && fgetc(stdin) == EOF);
    struct mtd_info m = { size, 0x20000, bytes };
    for (unsigned i = 0; i < 2; i++) {
        struct zte_slot_probe result;
        zte_probe_slot(&m, i ? 0x2000000 : 0x700000, 0x1900000, &result);
        printf("%u %u %llx\n", (unsigned)result.found_hdr, (unsigned)result.is_openwrt,
               (unsigned long long)result.hdr_off);
    }
    free(bytes);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dumps", type=Path, nargs="+")
    args = parser.parse_args()
    src = SOURCE.read_text()
    probe = src[src.index("#define ZTE_VERHDR_SIZE"):src.index("static int zte_dualslot_parse(")]
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "slot-test"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-x", "c",
                        "-o", binary, "-"], input=(PRE + probe + POST).encode(), check=True)
        for path in args.dumps:
            for data in AUDIT["load"](path):
                info = AUDIT["inspect"](data)
                result = subprocess.run([binary], input=data, stdout=subprocess.PIPE,
                                        check=True, timeout=30).stdout.decode().splitlines()
                if len(result) != 2:
                    raise ValueError("missing probe output")
                for label, row in zip(("A", "B"), result):
                    slot = info[label]
                    found, owrt, pos = row.split()
                    # Real H196A V9 U-Boot (pdt_getimgindex) checks flag==0, magic, and crc1
                    # (audit-nand.py already asserts valid primary crc1 on every slot).
                    if not int(found):
                        raise ValueError("C probe rejected a crc1-valid slot header")
                    if int(found) and int(pos, 16) != int(slot["header"], 16):
                        raise ValueError("C and Python disagree about header location")
                    if int(owrt):
                        raise ValueError("stock incorrectly classified as OpenWrt")
                    print(slot["version"], label, "header accepted" if int(found)
                          else "header rejected", "OpenWrt=false")
                    count += 1
    print(f"PASS {count} stock slot probes. No physical NAND, ECC or OOB emulated.")


if __name__ == "__main__":
    main()
