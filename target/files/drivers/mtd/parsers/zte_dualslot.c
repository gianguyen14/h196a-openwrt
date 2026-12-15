// SPDX-License-Identifier: GPL-2.0-only
/*
 * Dual-slot MTD partition parser for ZTE ZX279128S routers (ZXHN H196A V9).
 *
 * Preserves all fixed read-only factory partitions from Device Tree (including
 * their of_node links so nvmem-layout cells like tag/macaddr@1e bind cleanly),
 * scans the two 25 MiB ZTE firmware slots (Slot A and Slot B) for valid 512B
 * ZTE version headers (verifying flag==0, inner magic, and crc1 — matching
 * real H196A V9 cspboot pdt_getimgindex, since factory-programmed Slot A
 * units carry a valid crc1 with stale crc2) whose rootfs starts with plaintext
 * SquashFS ("hsqs"), selects the slot with the highest serial, and exposes:
 *   - firmware     (active 25 MiB slot, RW for validated sysupgrade)
 *   - kernel       (active slot kernel extent, RO)
 *   - rootfs       (active slot SquashFS covered by cspboot rSize CRC, RO)
 *   - header       (active slot 128 KiB version header block, RW)
 *   - rootfs_data  (remaining eraseblocks after header inside active slot, RW)
 *   - peer_slot    (inactive peer slot holding stock firmware, RO)
 *   - unused_upper (flash above Slot B, RO)
 *
 * Keeping rootfs_data strictly AFTER the version header and sizing rootfs to
 * the exact padded rSize prevents mtdsplit_squashfs from ever creating a
 * rogue overlay inside cspboot's CRC window, guarantees overlay writes never
 * invalidate cspboot's rootfs CRC, never corrupt the slot header, never touch
 * the untouched stock peer slot, and never touch upper NAND.
 */

#include <linux/crc32.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mtd/mtd.h>
#include <linux/mtd/partitions.h>
#include <linux/of.h>
#include <linux/slab.h>

#define ZTE_VERHDR_SIZE		0x200
#define ZTE_HDR_FLAG_OFF	0x04
#define ZTE_HDR_KSIZE_OFF	0x34
#define ZTE_HDR_RSIZE_OFF	0x40
#define ZTE_HDR_CRC1_OFF	0xa4
#define ZTE_HDR_MAGIC_OFF	0xf4
#define ZTE_HDR_SERIAL_OFF	0x1f4
#define SQUASHFS_MAGIC_LE	0x73717368U /* "hsqs" */

static const u8 zte_inner_magic[16] = {
	0x33, 0x33, 0x33, 0x33, 0x66, 0x66, 0x66, 0x66,
	0x99, 0x99, 0x99, 0x99, 0xcc, 0xcc, 0xcc, 0xcc,
};

struct zte_slot_probe {
	bool found_hdr;
	bool is_openwrt;
	u32 serial;
	u64 hdr_off;
	u64 rootfs_off;
	u64 rootfs_size;
};

static u32 zte_crc32(const void *buf, size_t len)
{
	return crc32(~0U, buf, len) ^ ~0U;
}

/*
 * Advance logical_len good bytes from base inside [base, limit), skipping
 * SPI-NAND bad eraseblocks the same way fw_flashing and cspboot do.
 */
static bool zte_advance_good_blocks(struct mtd_info *master, u64 base,
				    u64 limit, u64 logical_len, u64 *out_phys)
{
	u64 phys = base;
	u64 good = 0;

	while (phys + master->erasesize <= limit) {
		if (mtd_block_isbad(master, phys) > 0) {
			phys += master->erasesize;
			continue;
		}
		if (good == logical_len) {
			*out_phys = phys;
			return true;
		}
		good += master->erasesize;
		phys += master->erasesize;
	}

	return false;
}

static bool zte_probe_slot(struct mtd_info *master, u64 base, u64 size,
			   struct zte_slot_probe *res)
{
	u8 *hdr;
	u64 off, rootfs_phys = 0;
	size_t retlen;
	u32 flag, ksize, rsize, crc1, serial, fs_magic;
	u64 rootfs_rel, rsize_aligned;

	memset(res, 0, sizeof(*res));
	if (!master->erasesize || base + size > master->size)
		return false;

	hdr = kmalloc(ZTE_VERHDR_SIZE, GFP_KERNEL);
	if (!hdr)
		return false;

	for (off = base; off + master->erasesize <= base + size;
	     off += master->erasesize) {
		if (mtd_block_isbad(master, off) > 0)
			continue;
		if (mtd_read(master, off, ZTE_VERHDR_SIZE, &retlen, hdr) ||
		    retlen != ZTE_VERHDR_SIZE)
			continue;
		flag = le32_to_cpup((__le32 *)(hdr + ZTE_HDR_FLAG_OFF));
		if (flag != 0)
			continue;

		if (memcmp(hdr + ZTE_HDR_MAGIC_OFF, zte_inner_magic,
			   sizeof(zte_inner_magic)) != 0)
			continue;

		/*
		 * Real H196A V9 U-Boot (pdt_getimgindex) checks only flag==0,
		 * 16B inner magic, and crc1 (0..0xa4). Factory-programmed
		 * Slot A units (C3/C6/C10) have valid crc1 with stale crc2.
		 */
		crc1 = le32_to_cpup((__le32 *)(hdr + ZTE_HDR_CRC1_OFF));
		if (zte_crc32(hdr, ZTE_HDR_CRC1_OFF) != crc1)
			continue;

		ksize = le32_to_cpup((__le32 *)(hdr + ZTE_HDR_KSIZE_OFF));
		rsize = le32_to_cpup((__le32 *)(hdr + ZTE_HDR_RSIZE_OFF));
		serial = le32_to_cpup((__le32 *)(hdr + ZTE_HDR_SERIAL_OFF));

		res->found_hdr = true;
		res->serial = serial;
		res->hdr_off = off;

		/* cspboot derives rootfs start as ALIGN(ksize, erasesize) good bytes */
		rootfs_rel = ALIGN((u64)ksize, master->erasesize);
		rsize_aligned = ALIGN((u64)rsize, master->erasesize);
		if (rootfs_rel >= master->erasesize &&
		    rsize_aligned >= master->erasesize &&
		    zte_advance_good_blocks(master, base, off, rootfs_rel, &rootfs_phys) &&
		    rootfs_phys + rsize_aligned <= off) {
			if (!mtd_read(master, rootfs_phys, sizeof(fs_magic),
				      &retlen, (u8 *)&fs_magic) &&
			    retlen == sizeof(fs_magic) &&
			    le32_to_cpu((__le32)fs_magic) == SQUASHFS_MAGIC_LE) {
				res->is_openwrt = true;
				res->rootfs_off = rootfs_phys;
				/*
				 * Cap rootfs to exact rsize_aligned so mtdsplit_squashfs
				 * computes size==0 and never splits a duplicate rootfs_data
				 * inside cspboot's CRC-checked region.
				 */
				res->rootfs_size = rsize_aligned;
			}
		}
		break;
	}

	kfree(hdr);
	return res->found_hdr;
}

static int zte_dualslot_parse(struct mtd_info *master,
			      const struct mtd_partition **pparts,
			      struct mtd_part_parser_data *data)
{
	struct device_node *np = mtd_get_of_node(master);
	struct device_node *part_node, *child;
	struct mtd_partition *parts;
	u32 slot_a[2], slot_b[2];
	struct zte_slot_probe pa, pb, *act = NULL;
	u64 act_base = 0, act_size = 0, peer_base = 0, peer_size = 0, upper_start;
	int fixed_cnt = 0, idx = 0, max_parts;

	part_node = of_get_child_by_name(np, "partitions");
	if (!part_node)
		return -EINVAL;

	if (of_property_read_u32_array(part_node, "zte,slot-a", slot_a, 2) ||
	    of_property_read_u32_array(part_node, "zte,slot-b", slot_b, 2)) {
		of_node_put(part_node);
		return -EINVAL;
	}

	for_each_child_of_node(part_node, child)
		fixed_cnt++;

	/* Fixed DT partitions + up to 7 dynamic dual-slot partitions */
	max_parts = fixed_cnt + 8;
	parts = kcalloc(max_parts, sizeof(*parts), GFP_KERNEL);
	if (!parts) {
		of_node_put(part_node);
		return -ENOMEM;
	}

	for_each_child_of_node(part_node, child) {
		u32 reg[2];
		const char *label = NULL;

		if (of_property_read_u32_array(child, "reg", reg, 2))
			continue;
		of_property_read_string(child, "label", &label);
		parts[idx].name = label ? label : child->name;
		parts[idx].offset = reg[0];
		parts[idx].size = reg[1];
		parts[idx].of_node = of_node_get(child);
		if (of_property_read_bool(child, "read-only"))
			parts[idx].mask_flags |= MTD_WRITEABLE;
		idx++;
	}

	zte_probe_slot(master, slot_a[0], slot_a[1], &pa);
	zte_probe_slot(master, slot_b[0], slot_b[1], &pb);

	pr_info("zte-dualslot: slot A (0x%x): hdr=%d owrt=%d serial=%u | slot B (0x%x): hdr=%d owrt=%d serial=%u\n",
		slot_a[0], pa.found_hdr, pa.is_openwrt, pa.serial,
		slot_b[0], pb.found_hdr, pb.is_openwrt, pb.serial);

	if (pa.is_openwrt && (!pb.is_openwrt || pa.serial >= pb.serial)) {
		act = &pa;
		act_base = slot_a[0];
		act_size = slot_a[1];
		peer_base = slot_b[0];
		peer_size = slot_b[1];
	} else if (pb.is_openwrt) {
		act = &pb;
		act_base = slot_b[0];
		act_size = slot_b[1];
		peer_base = slot_a[0];
		peer_size = slot_a[1];
	}

	if (act) {
		u64 data_off = act->hdr_off + master->erasesize;
		u64 slot_end = act_base + act_size;

		pr_info("zte-dualslot: active OpenWrt slot @ 0x%llx (rootfs 0x%llx+0x%llx, hdr 0x%llx, data 0x%llx)\n",
			act_base, act->rootfs_off, act->rootfs_size,
			act->hdr_off, data_off);

		parts[idx].name = "firmware";
		parts[idx].offset = act_base;
		parts[idx].size = act_size;
		idx++;

		parts[idx].name = "kernel";
		parts[idx].offset = act_base;
		parts[idx].size = act->rootfs_off - act_base;
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;

		parts[idx].name = "rootfs";
		parts[idx].offset = act->rootfs_off;
		parts[idx].size = act->rootfs_size;
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;

		parts[idx].name = "header";
		parts[idx].offset = act->hdr_off;
		parts[idx].size = master->erasesize;
		idx++;

		if (data_off + master->erasesize <= slot_end) {
			parts[idx].name = "rootfs_data";
			parts[idx].offset = data_off;
			parts[idx].size = slot_end - data_off;
			idx++;
		}

		parts[idx].name = "peer_slot";
		parts[idx].offset = peer_base;
		parts[idx].size = peer_size;
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;
	} else {
		/* Initramfs / stock-only flash: keep both slots read-only. */
		parts[idx].name = "slot_a";
		parts[idx].offset = slot_a[0];
		parts[idx].size = slot_a[1];
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;

		parts[idx].name = "slot_b";
		parts[idx].offset = slot_b[0];
		parts[idx].size = slot_b[1];
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;
	}

	upper_start = max((u64)slot_a[0] + slot_a[1], (u64)slot_b[0] + slot_b[1]);
	if (upper_start < master->size) {
		parts[idx].name = "unused_upper";
		parts[idx].offset = upper_start;
		parts[idx].size = master->size - upper_start;
		parts[idx].mask_flags = MTD_WRITEABLE;
		idx++;
	}

	of_node_put(part_node);
	*pparts = parts;
	return idx;
}

static const struct of_device_id zte_dualslot_of_match[] = {
	{ .compatible = "zte,zx279128s-dualslot-partitions" },
	{},
};
MODULE_DEVICE_TABLE(of, zte_dualslot_of_match);

static struct mtd_part_parser zte_dualslot_parser = {
	.parse_fn = zte_dualslot_parse,
	.name = "zte-dualslot",
	.of_match_table = zte_dualslot_of_match,
};
module_mtd_part_parser(zte_dualslot_parser);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Dual-slot MTD partition parser for ZTE ZX279128S routers");
