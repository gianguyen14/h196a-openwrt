/* ARM uClibc LD_PRELOAD virtual 128 MiB SPI-NAND harness for unmodified stock /bin/fw_flashing.
 *
 * Compile:
 *   arm-linux-gnueabi-gcc -nostdlib -shared -fPIC -Wl,--hash-style=sysv -O2 \
 *     -o emu_fw_flashing.so scripts/emu/emu_fw_flashing.c
 *
 * Models Winbond W25N01GV (128 MiB, 128 KiB eraseblock, 2 KiB page, 64 B OOB)
 * backed by EMU_NAND_FILE, redirects /proc/zte/verinfo/versionstates to EMU_VERSTATES,
 * and intercepts reboot() cleanly without affecting the host system.
 */
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;

extern int printf(const char *fmt, ...);
extern int fflush(void *stream);
extern int strcmp(const char *a, const char *b);
extern void *memset(void *dst, int c, unsigned int n);
extern void *fdopen(int fd, const char *mode);
extern char *getenv(const char *name);
extern void _exit(int status);

static int sys_open(const char *p, int flags, int mode) {
    register int r0 __asm__("r0") = (int)p;
    register int r1 __asm__("r1") = flags;
    register int r2 __asm__("r2") = mode;
    register int r7 __asm__("r7") = 5;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static int sys_close(int fd) {
    register int r0 __asm__("r0") = fd;
    register int r7 __asm__("r7") = 6;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7) : "memory");
    return r0;
}

static int sys_lseek(int fd, int off, int whence) {
    register int r0 __asm__("r0") = fd;
    register int r1 __asm__("r1") = off;
    register int r2 __asm__("r2") = whence;
    register int r7 __asm__("r7") = 19;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static int sys_write(int fd, const void *buf, unsigned int cnt) {
    register int r0 __asm__("r0") = fd;
    register int r1 __asm__("r1") = (int)buf;
    register int r2 __asm__("r2") = (int)cnt;
    register int r7 __asm__("r7") = 4;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static int g_mtd_fd = -1;
static unsigned int g_erases = 0;

struct mtd_info_user {
    unsigned char type;
    uint32_t flags;
    uint32_t size;
    uint32_t erasesize;
    uint32_t writesize;
    uint32_t oobsize;
    uint64_t padding;
};

struct erase_info_user {
    uint32_t start;
    uint32_t length;
};

static const char *map_verstates(const char *p) {
    if (p && (strcmp(p, "/proc/zte/verinfo/versionstates") == 0 ||
              strcmp(p, "/proc/csp/versionstates") == 0)) {
        const char *v = getenv("EMU_VERSTATES");
        if (v) return v;
    }
    return p;
}

int open(const char *path, int flags, int mode) {
    if (path && strcmp(path, "/dev/mtd0") == 0) {
        const char *v = getenv("EMU_NAND_FILE");
        if (!v) return -1;
        int fd = sys_open(v, 2 /* O_RDWR */, 0666);
        if (fd >= 0) g_mtd_fd = fd;
        return fd < 0 ? -1 : fd;
    }
    int fd = sys_open(map_verstates(path), flags, mode);
    return fd < 0 ? -1 : fd;
}

void *fopen(const char *path, const char *mode) {
    int fd = sys_open(map_verstates(path), 0, 0666);
    if (fd < 0) return (void *)0;
    return fdopen(fd, mode);
}

int close(int fd) {
    if (fd == g_mtd_fd) g_mtd_fd = -1;
    int r = sys_close(fd);
    return r < 0 ? -1 : r;
}

int ioctl(int fd, unsigned long req, void *arg) {
    if (fd != g_mtd_fd) return 0;
    if (req == 0x80204d01UL) { /* MEMGETINFO */
        struct mtd_info_user *info = (struct mtd_info_user *)arg;
        memset(info, 0, sizeof(*info));
        info->type = 4;
        info->flags = 0x400;
        info->size = 0x08000000U;      /* 128 MiB W25N01GV */
        info->erasesize = 0x00020000U; /* 128 KiB */
        info->writesize = 0x00000800U; /* 2 KiB */
        info->oobsize = 64;
        return 0;
    }
    if (req == 0x40084d0bUL) { /* MEMGETBADBLOCK */
        return 0;
    }
    if (req == 0x40084d02UL) { /* MEMERASE */
        struct erase_info_user *ei = (struct erase_info_user *)arg;
        unsigned char ff[4096];
        memset(ff, 0xff, sizeof(ff));
        sys_lseek(fd, (int)ei->start, 0);
        uint32_t rem = ei->length;
        while (rem > 0) {
            uint32_t chunk = rem > sizeof(ff) ? sizeof(ff) : rem;
            sys_write(fd, ff, chunk);
            rem -= chunk;
        }
        g_erases++;
        return 0;
    }
    return -1;
}

unsigned int sleep(unsigned int s) { (void)s; return 0; }
int reboot(int cmd) {
    printf("[emu_mtd] REBOOT intercepted (cmd=0x%x), total_erases=%u\n", cmd, g_erases);
    fflush((void *)0);
    _exit(0);
    return 0;
}
