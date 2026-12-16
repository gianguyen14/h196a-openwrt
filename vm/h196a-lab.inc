/* SPDX-License-Identifier: GPL-2.0-or-later
 * Include at end of QEMU 10.0.13 hw/arm/vexpress.c for init_cpus().
 * Control register shadows only. PCIe ports have no endpoints.
 */
#include "qspi.inc"

static uint8_t *lab_ram(const char *name, hwaddr addr, hwaddr size)
{
    MemoryRegion *mr = g_new0(MemoryRegion, 1);
    memory_region_init_ram(mr, NULL, name, size, &error_fatal);
    memory_region_add_subregion(get_system_memory(), addr, mr);
    return memory_region_get_ram_ptr(mr);
}

/* ZX register positions from include/linux/amba/serial.h. Only console
 * functions are modelled. The modem control bits in FR are not translated. */
static void lab_uart(hwaddr addr, qemu_irq irq, Chardev *chr)
{
    static const uint16_t map[][3] = {
        { 4, 0, 4 }, { 0x14, 0x18, 4 }, { 0x24, 0x24, 8 },
        { 0x30, 0x2c, 12 }, { 0x40, 0x38, 20 }, { 0xfe0, 0xfe0, 32 }
    };
    DeviceState *dev = qdev_new("pl011");
    SysBusDevice *bus = SYS_BUS_DEVICE(dev);
    qdev_prop_set_chr(dev, "chardev", chr);
    sysbus_realize_and_unref(bus, &error_fatal);
    sysbus_connect_irq(bus, 0, irq);
    for (size_t i = 0; i < ARRAY_SIZE(map); i++) {
        MemoryRegion *mr = g_new0(MemoryRegion, 1);
        memory_region_init_alias(mr, OBJECT(dev), "zte-uart-window",
                                 sysbus_mmio_get_region(bus, 0),
                                 map[i][1], map[i][2]);
        memory_region_add_subregion(get_system_memory(), addr + map[i][0], mr);
    }
}

typedef struct LabMDIO {
    MemoryRegion regs;
    uint32_t bus[6];
    uint16_t phy[4][32];
} LabMDIO;

static uint64_t lab_mdio_read(void *opaque, hwaddr off, unsigned size)
{
    LabMDIO *m = opaque;
    return off < sizeof(m->bus) ? m->bus[off >> 2] : 0;
}

static void lab_mdio_write(void *opaque, hwaddr off, uint64_t v, unsigned size)
{
    LabMDIO *m = opaque;
    if (off >= sizeof(m->bus)) {
        return;
    }
    m->bus[off >> 2] = v;
    if (off == 0x14 && (v & 0x4000)) {
        unsigned port = ((v >> 5) & 31) - 10;
        unsigned reg = v & 31;
        if (v & 0x800) {
            m->bus[2] = port < 4 ? m->phy[port][reg] : 0xffff;
        } else if ((v & 0x400) && port < 4 && (reg == 0 || reg >= 4)) {
            m->phy[port][reg] = m->bus[1] & (reg == 0 ? 0x7dff : 0xffff);
        }
        m->bus[4] = 1;
    }
}

static const MemoryRegionOps mdio_ops = {
    .read = lab_mdio_read, .write = lab_mdio_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = { .min_access_size = 4, .max_access_size = 4 }
};

static void lab_peripherals(MachineState *ms)
{
    LabMDIO *m = g_new0(LabMDIO, 1);
    uint8_t *eth = lab_ram("eth-registers", 0x92000000, 0x400000);
    /* Idle indirect interfaces. No DMA, table lookups or forwarding. */
    stl_le_p(eth + 0x344018, 1);
    stl_le_p(eth + 0x388018, 1);
    stl_le_p(eth + 0x38c018, 1);
    stl_le_p(eth + 0x39c018, 1);
    for (int i = 0; i < 4; i++) {
        /* Generic Clause 22 PHY, synthetic ID, no carrier. */
        m->phy[i][0] = 0x1000;
        m->phy[i][1] = 0x7909;
        m->phy[i][2] = 0x1234;
        m->phy[i][3] = 0x5670 + i;
        m->phy[i][4] = 0x1e1;
        m->phy[i][9] = 0x200;
        m->phy[i][15] = 0x3000;
    }
    memory_region_init_io(&m->regs, OBJECT(ms), &mdio_ops, m, "lab-mdio", 0x18);
    memory_region_add_subregion(get_system_memory(), 0x9a101000, &m->regs);
    for (int port = 0; port < 2; port++) {
        uint8_t *dbi = lab_ram(port ? "pcie1" : "pcie0",
                               0xf000000 + port * 0x100000, 0x4000);
        stl_le_p(dbi, 0x00011b36);
        dbi[6] = 0x10;
        dbi[0xe] = 1;
        dbi[0x34] = 0x70;
        stl_le_p(dbi + 0x70, 0x00420010);
        stl_le_p(dbi + 0x7c, 0x11);
        lab_ram(port ? "ctrl1" : "ctrl0", 0x9500000 + port * 0x100000, 0x1000);
    }
}

/* Wait on the SRAM vector instead of GIC SGI for the OpenWrt SMP path. */
static void lab_secondary(ARMCPU *cpu, const struct arm_boot_info *info)
{
    static const ARMInsnFixup code[] = {
        { 0xe59f0010 }, /* ldr r0, [pc, #16] */
        { 0xe320f002 }, /* wfe */
        { 0xe5901000 }, /* ldr r1, [r0] */
        { 0xe3510000 }, /* cmp r1, #0 */
        { 0x0afffffb }, /* beq wfe */
        { 0xe12fff11 }, /* bx r1 */
        { 0x00200804 },
        { 0, FIXUP_TERMINATOR }
    };
    arm_write_bootloader("h196a-secondary", arm_boot_address_space(cpu, info),
                         info->smp_loader_start, code, NULL);
}

static int lab_atag(const struct arm_boot_info *info, void *p)
{
    FILE *in = fopen(getenv("H196A_LAB_OEM"), "rb");
    if (!in || fread(p, 1, 0x554, in) != 0x554 || fgetc(in) != EOF || ferror(in)) {
        error_report("Expected H196A lab handoff");
        exit(1);
    }
    fclose(in);
    return 0x554;
}

static void h196a_lab_init(MachineState *ms)
{
    static struct arm_boot_info boot;
    qemu_irq pic[GIC_EXT_IRQS];
    uint8_t *top, *i2c;
    memory_region_add_subregion(get_system_memory(), 0x40000000, ms->ram);
    init_cpus(ms, ms->cpu_type, TYPE_A9MPCORE_PRIV, 0x800000, pic, false, false);
    sysbus_create_varargs("l2x0", 0xc00000, NULL);
    lab_uart(0x94404000, pic[11], serial_hd(0));
    lab_uart(0x94405000, pic[12], serial_hd(1));
    lab_ram("sram", 0x200000, 0x2000);
    top = lab_ram("topcrm", 0x94000000, 0x1000);
    /* 200 MHz CPU selection gives the A9 timer QEMU's 100 MHz. */
    stl_le_p(top + 0x0c, 3 << 13);
    stl_le_p(top + 0x18, (8 << 6) | 9);
    stl_le_p(top + 0x28, (20 << 6) | 9);
    stl_le_p(top + 0x40, 3u << 6);
    /* Constant ADC sample and conversion-ready flag. */
    stl_le_p(lab_ram("syscrm", 0x94100000, 0x1000) + 0x38, 0x1000 | 512);
    lab_ram("pinctrl", 0x94200000, 0x1000);
    lab_ram("lspcrm", 0x94400000, 0x1000);
    stl_le_p(lab_ram("gpio", 0x94407000, 0x1000) + 0x14, 0x440);
    lab_ram("ethcrm", 0x9a100000, 0x1000);
    i2c = lab_ram("i2c0", 0x9a102000, 0x1000);
    stl_le_p(i2c + 0x2c, 2);
    stl_le_p(i2c + 0x30, 2);
    h196a_qspi(ms);
    lab_peripherals(ms);
    if (getenv("H196A_LAB_OEM")) {
        boot.atag_board = lab_atag;
    } else {
        boot.write_secondary_boot = lab_secondary;
    }
    boot.ram_size = ms->ram_size;
    boot.loader_start = 0x40000000;
    boot.board_id = -1;
    boot.gic_cpu_if_addr = 0x800100;
    boot.smp_loader_start = 0x200000;
    boot.smp_bootreg_addr = 0x200804;
    arm_load_kernel(ARM_CPU(first_cpu), ms, &boot);
}

static void h196a_lab_machine_init(MachineClass *mc)
{
    mc->desc = "H196A V9 lab";
    mc->init = h196a_lab_init;
    mc->max_cpus = 2;
    mc->default_cpu_type = ARM_CPU_TYPE_NAME("cortex-a9");
    mc->default_ram_id = "h196a-lab.ram";
    mc->ignore_memory_transaction_failures = true;
}
DEFINE_MACHINE("h196a-lab", h196a_lab_machine_init)
