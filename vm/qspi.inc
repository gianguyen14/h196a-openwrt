/* SPDX-License-Identifier: GPL-2.0-or-later
 * Synchronous ZX PIO and volatile Winbond NAND. No DMA, ECC or wear.
 */
#define LAB_MAIN (128u << 20)
#define LAB_PAGE 2048u
#define LAB_ERASE (128u << 10)
#define LAB_SPARE (LAB_MAIN / LAB_PAGE * 64)

typedef struct LabFlash {
    MemoryRegion mmio;
    uint32_t regs[16];
    uint8_t features[256], cache[LAB_PAGE + 64], fifo[4096], *nand, *spare;
    unsigned pos, len, col;
    bool wel, oem;
} LabFlash;

static void lab_start(LabFlash *s)
{
    uint8_t cmd = s->regs[8];
    unsigned addr = (s->regs[4] & 16) ? s->regs[7] : 0;
    unsigned row = (addr & 0xffff) * LAB_PAGE;
    s->col = addr & 0xffff;
    s->pos = 0;
    s->len = (s->regs[4] & 3) ? (s->regs[6] & 4095) + 1 : 0;
    s->regs[1] = 0;
    s->regs[11] = 1;
    memset(s->fifo, 0xff, sizeof(s->fifo));
    switch (cmd) {
    case 0xff:
        s->wel = false;
        s->features[0xc0] = 0;
        break;
    case 0x9f: {
        unsigned n = (s->regs[4] & 0x14) ? 0 : 1;
        s->fifo[n] = 0xef;
        s->fifo[n + 1] = 0xaa;
        s->fifo[n + 2] = 0x21;
        break;
    }
    case 0x0f:
        s->fifo[0] = s->features[addr & 255];
        if (addr == 0xc0 && s->wel) {
            s->fifo[0] |= 2;
        }
        break;
    case 0x1f: case 0xc2:
        break;
    case 6: s->wel = true; break;
    case 4: s->wel = false; break;
    case 0x13:
        memcpy(s->cache, s->nand + row, LAB_PAGE);
        memcpy(s->cache + LAB_PAGE, s->spare + row / LAB_PAGE * 64, 64);
        s->features[0xc0] = 0;
        break;
    case 3: case 0x0b: case 0x3b: case 0x6b: case 0xbb: case 0xeb:
        if (s->col < sizeof(s->cache)) {
            memcpy(s->fifo, s->cache + s->col, MIN(s->len, sizeof(s->cache) - s->col));
        }
        break;
    case 2: case 0x32:
        memset(s->cache, 0xff, sizeof(s->cache));
        break;
    case 0x84: case 0x34:
        break;
    case 0x10: case 0xd8: {
        /* OEM configuration or OpenWrt slot A only, always in RAM. */
        unsigned lo = s->oem ? 3 : 7;
        unsigned hi = s->oem ? 7 : 32;
        bool ok = s->wel && row >= (lo << 20) && row < (hi << 20);
        s->features[0xc0] = ok ? 0 : (cmd == 0x10 ? 8 : 4);
        if (ok && cmd == 0xd8) {
            unsigned base = row & ~(LAB_ERASE - 1);
            memset(s->nand + base, 0xff, LAB_ERASE);
            memset(s->spare + base / LAB_PAGE * 64, 0xff, LAB_ERASE / LAB_PAGE * 64);
        } else if (ok) {
            for (unsigned i = 0; i < LAB_PAGE; i++) {
                s->nand[row + i] &= s->cache[i];
            }
            for (unsigned i = 0; i < 64; i++) {
                s->spare[row / LAB_PAGE * 64 + i] &= s->cache[LAB_PAGE + i];
            }
        }
        s->wel = false;
        break;
    }
    default:
        s->regs[11] |= 2;
        break;
    }
}

static uint64_t lab_read(void *opaque, hwaddr off, unsigned size)
{
    LabFlash *s = opaque;
    if (off == 0x34) {
        unsigned left = (s->len - s->pos + 3) / 4;
        return (16 << 16) | (MIN(16u, left) << 8);
    }
    if (off == 0x38) {
        uint32_t v;
        if (s->pos >= s->len) {
            return 0;
        }
        v = ldl_le_p(s->fifo + s->pos);
        s->pos = MIN(s->len, s->pos + 4);
        return v;
    }
    return off < sizeof(s->regs) ? s->regs[off >> 2] : 0;
}

static void lab_write(void *opaque, hwaddr off, uint64_t value, unsigned size)
{
    LabFlash *s = opaque;
    if (off >= sizeof(s->regs)) {
        return;
    }
    s->regs[off >> 2] = value;
    if (off == 8) {
        s->regs[2] = (value & 1) ? 3 : 0;
    } else if (off == 0x30) {
        s->regs[11] &= ~value;
    } else if (off == 4 && (value & 1)) {
        lab_start(s);
    } else if (off == 0x38 && s->pos < s->len) {
        uint8_t cmd = s->regs[8];
        if (cmd == 0x1f) {
            s->features[s->col & 255] = value;
        } else if (cmd == 2 || cmd == 0x32 || cmd == 0x84 || cmd == 0x34) {
            for (unsigned n = 0; n < 4 && s->pos + n < s->len; n++) {
                unsigned i = s->col + s->pos + n;
                if (i < sizeof(s->cache)) {
                    s->cache[i] = value >> (8 * n);
                }
            }
        }
        s->pos = MIN(s->len, s->pos + 4);
    }
}

static const MemoryRegionOps lab_ops = {
    .read = lab_read, .write = lab_write, .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = { .min_access_size = 4, .max_access_size = 4 }
};

static void h196a_qspi(MachineState *ms)
{
    LabFlash *s = g_new0(LabFlash, 1);
    const char *name = getenv("H196A_LAB_NAND");
    const char *state = getenv("H196A_LAB_STATE_FD");
    s->oem = getenv("H196A_LAB_OEM") != NULL;
    if (state) {
        char path[80], target[80] = {0};
        int fd = atoi(state);
        struct stat st;
        size_t total = LAB_MAIN + LAB_SPARE;
        snprintf(path, sizeof(path), "/proc/self/fd/%d", fd);
        if (fd < 3 || name || s->oem ||
            readlink(path, target, sizeof(target) - 1) < 0 ||
            strcmp(target, "/memfd:h196a-lab (deleted)") ||
            fstat(fd, &st) || st.st_size != total ||
            fcntl(fd, F_GET_SEALS) != (F_SEAL_GROW | F_SEAL_SHRINK | F_SEAL_SEAL)) {
            error_report("Expected sealed-size H196A lab memfd");
            exit(1);
        }
        s->nand = mmap(NULL, total, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (s->nand == MAP_FAILED) {
            error_report("Volatile NAND mapping failed");
            exit(1);
        }
        s->spare = s->nand + LAB_MAIN;
    } else {
        s->spare = g_malloc(LAB_SPARE);
        memset(s->spare, 0xff, LAB_SPARE);
        s->nand = g_malloc(LAB_MAIN);
        memset(s->nand, 0xff, LAB_MAIN);
        if (name) {
            FILE *in = fopen(name, "rb");
            if (!in || fread(s->nand, 1, LAB_MAIN, in) != LAB_MAIN ||
                fgetc(in) != EOF || ferror(in)) {
                error_report("Expected 128 MiB main-area input");
                exit(1);
            }
            fclose(in);
        }
    }
    s->features[0xb0] = 0x18;
    memory_region_init_io(&s->mmio, OBJECT(ms), &lab_ops, s, "lab-qspi", 0x1000);
    memory_region_add_subregion(get_system_memory(), 0x94406000, &s->mmio);
}
