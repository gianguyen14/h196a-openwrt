/* ARM uClibc LD_PRELOAD verification harness for unmodified stock H196A V9 /bin/cspd.
 *
 * Compile:
 *   arm-linux-gnueabi-gcc -nostdlib -shared -fPIC -Wl,--hash-style=sysv -O2 \
 *     -o emu_cspd.so scripts/emu/emu_cspd.c
 *
 * Intercepts DBShmSrvInit() right after uClibc initialization, registers stock
 * upgrade hooks (haikuiUpgradeCommon + pdtUpgradeCommon), and executes the
 * unmodified stock verification functions directly on EMU_FW_PATH:
 *   - VerifySign (0x0010a840)
 *   - NandFlashHeader_Check (0x0010b090)
 *   - downUpgradeCheck (0x00113adc)
 *   - UpgradeCheckFirmware (0x0010ef68, incl. UpgradeCheckUpgradeKey 0x0010be88)
 */
typedef unsigned int uint32_t;

extern int printf(const char *fmt, ...);
extern int fflush(void *stream);
extern int strcmp(const char *a, const char *b);
extern void *fdopen(int fd, const char *mode);
extern char *getenv(const char *name);
extern void _exit(int status);

static int sys_open(const char *path, int flags, int mode) {
    register int r0 __asm__("r0") = (int)path;
    register int r1 __asm__("r1") = flags;
    register int r2 __asm__("r2") = mode;
    register int r7 __asm__("r7") = 5;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static const char *map_path(const char *p) {
    if (p && (strcmp(p, "/proc/zte/verinfo/versionstates") == 0 ||
              strcmp(p, "/proc/csp/versionstates") == 0)) {
        const char *m = getenv("EMU_VERSTATES");
        if (m) return m;
    }
    return p;
}

int open(const char *path, int flags, int mode) {
    int r = sys_open(map_path(path), flags, mode);
    return r < 0 ? -1 : r;
}

void *fopen(const char *path, const char *mode) {
    int flags = 0;
    if (mode && mode[0] == 'r' && mode[1] == 'b' && mode[2] == '+') flags = 2;
    else if (mode && mode[0] == 'w') flags = 0x241;
    int fd = sys_open(map_path(path), flags, 0666);
    if (fd < 0) return (void *)0;
    return fdopen(fd, mode);
}

int ProcUserLog(const char *file, int line, const char *func, int level, int p1, int p2, const char *fmt, ...) {
    (void)file; (void)line; (void)level; (void)p1; (void)p2; (void)func; (void)fmt;
    return 0;
}

int dbAPIGetView(const char *view, const char *inst, unsigned char *buf) {
    const char *curver = getenv("EMU_CUR_VER");
    if (!curver) curver = "V9.0.0C8_VN1";
    (void)view; (void)inst;
    unsigned int i = 0;
    while (curver[i] && i < 60) {
        buf[0x46c + i] = (unsigned char)curver[i];
        i++;
    }
    buf[0x46c + i] = 0;
    return 0;
}

int GetTagParam(int tag_id, unsigned char *buf, int max_len, int *out_len) {
    (void)tag_id; (void)buf; (void)max_len; (void)out_len;
    return -1;
}

int SELF(void *pid) { (void)pid; return 0; }
int ASEND(int event, int a, int b, void *dst) {
    (void)event; (void)a; (void)b; (void)dst;
    return 0;
}

typedef int (*fn_void_t)(void);
typedef int (*fn_str_t)(const char *);

int DBShmSrvInit(void) {
    const char *fw = getenv("EMU_FW_PATH");
    if (!fw) _exit(1);

    fn_void_t haikuiUpgradeCommon = (fn_void_t)0x00109f90;
    fn_void_t pdtUpgradeCommon    = (fn_void_t)0x00113a6c;
    fn_str_t  VerifySign          = (fn_str_t)0x0010a840;
    fn_str_t  NandFlashHdrCheck   = (fn_str_t)0x0010b090;
    fn_str_t  downUpgradeCheck    = (fn_str_t)0x00113adc;
    fn_str_t  UpgradeCheckFw      = (fn_str_t)0x0010ef68;

    haikuiUpgradeCommon();
    pdtUpgradeCommon();
    *(uint32_t *)(0x001df970 + 0x934) = 0x0010be88; /* UpgradeCheckUpgradeKey */

    int r_sign = VerifySign(fw);
    int r_nand = NandFlashHdrCheck(fw);
    int r_down = downUpgradeCheck(fw);
    int r_full = UpgradeCheckFw(fw);
    printf("SUMMARY VerifySign=%d NandFlashHeader_Check=%d downUpgradeCheck=%d UpgradeCheckFirmware=%d\n",
           r_sign, r_nand, r_down, r_full);
    fflush((void *)0);
    _exit((r_sign == 0 && r_full == 0) ? 0 : 2);
    return 0;
}
