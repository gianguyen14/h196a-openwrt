# SPDX-License-Identifier: GPL-2.0-only
# Safe in-slot sysupgrade for ZTE ZXHN H196A V9 (preserves untouched stock peer_slot).

PART_NAME=firmware
REQUIRE_IMAGE_METADATA=1
RAMFS_COPY_BIN="/usr/bin/head /usr/bin/tr /usr/sbin/nanddump"

H196A_SLOT_MARKER="33333333cccccccc88888888dddddddd"
H196A_INNER_MAGIC="333333336666666699999999cccccccc"
H196A_KERNEL_EXTENT=$((0x400000))
H196A_SLOT_SIZE=$((0x1900000))
H196A_EBS=$((0x20000))

h196a_hex() {
	dd if="$1" bs=1 skip="$2" count="$3" 2>/dev/null | hexdump -v -e '1/1 "%02x"'
}

h196a_u32le() {
	local v="$1"
	printf "\\$(printf '%03o' $((v & 0xff)))"
	printf "\\$(printf '%03o' $(((v >> 8) & 0xff)))"
	printf "\\$(printf '%03o' $(((v >> 16) & 0xff)))"
	printf "\\$(printf '%03o' $(((v >> 24) & 0xff)))"
}

h196a_crc32_le() {
	# OpenWrt busybox gzip -1 -c footer contains IEEE CRC32 (4 bytes LE at EOF-8).
	gzip -1 -c | tail -c 8 | head -c 4
}

h196a_put() {
	dd of="$1" bs=1 seek="$2" conv=notrunc 2>/dev/null
}

h196a_read_hdr_at() {
	local dev="$1" off="$2" out="$3"
	if command -v nanddump >/dev/null 2>&1; then
		nanddump -q -l 512 -s "$off" --bb=skipbad -f "$out" "$dev" 2>/dev/null
	else
		dd if="$dev" of="$out" bs=512 skip=$((off / 512)) count=1 2>/dev/null
	fi
}

h196a_verify_hdr_file() {
	local f="$1" magic exp_c1 got_c1 exp_c2 got_c2
	magic=$(h196a_hex "$f" $((0xf4)) 16)
	[ "$magic" = "$H196A_INNER_MAGIC" ] || return 1
	exp_c1=$(h196a_hex "$f" $((0xa4)) 4)
	got_c1=$(dd if="$f" bs=1 count=$((0xa4)) 2>/dev/null | h196a_crc32_le | hexdump -v -e '1/1 "%02x"')
	[ "$exp_c1" = "$got_c1" ] || return 1
	exp_c2=$(h196a_hex "$f" $((0x1fc)) 4)
	got_c2=$(dd if="$f" bs=1 count=$((0x1fc)) 2>/dev/null | h196a_crc32_le | hexdump -v -e '1/1 "%02x"')
	[ "$exp_c2" = "$got_c2" ] || return 1
	return 0
}

h196a_read_slot_serial() {
	local part="$1" dev size off=0 tmp=/tmp/h196a-probe.hdr
	dev=/dev/mtd$(find_mtd_index "$part")
	[ -c "$dev" ] || return
	size=$(cat /sys/class/mtd/"${dev##*/}"/size)
	while [ "$off" -lt "$size" ]; do
		if h196a_read_hdr_at "$dev" "$off" "$tmp" && h196a_verify_hdr_file "$tmp"; then
			dd if="$tmp" bs=1 skip=$((0x1f4)) count=4 2>/dev/null | \
				hexdump -v -e '1/4 "%u"'
			rm -f "$tmp"
			return 0
		fi
		off=$((off + H196A_EBS))
	done
	rm -f "$tmp"
}

h196a_check_image() {
	local tar_file="$1" board_dir magic klen rlen fw_idx fw_size fw_off

	[ "$#" -eq 1 ] || return 1
	[ "$(get_magic_long "$tar_file")" = "73797375" ] || {
		echo "Invalid image: expected sysupgrade tar archive"
		return 1
	}

	fw_idx=$(find_mtd_index firmware)
	[ -n "$fw_idx" ] || {
		echo "Active OpenWrt 'firmware' slot partition not found"
		return 1
	}
	fw_off=$(cat /sys/class/mtd/mtd"$fw_idx"/offset)
	fw_size=$(cat /sys/class/mtd/mtd"$fw_idx"/size)
	if [ "$fw_size" != "$H196A_SLOT_SIZE" ] || \
	   { [ "$fw_off" != "$((0x00700000))" ] && [ "$fw_off" != "$((0x02000000))" ]; }; then
		echo "Unexpected active slot geometry: offset=$fw_off size=$fw_size"
		return 1
	fi

	board_dir=$(tar tf "$tar_file" | grep -m 1 '^sysupgrade-.*/$')
	case "$board_dir" in
	sysupgrade-zte_zxhn-h196a-v9/|sysupgrade-zte,zxhn-h196a-v9/) ;;
	*)
		echo "Invalid image: unexpected board directory '$board_dir'"
		return 1
		;;
	esac

	magic=$(tar xf "$tar_file" "${board_dir%/}/kernel" -O | dd bs=16 count=1 2>/dev/null | hexdump -v -e '16/1 "%02x"')
	[ "$magic" = "$H196A_SLOT_MARKER" ] || {
		echo "Invalid image: kernel missing 32-byte ZTE slot marker"
		return 1
	}
	magic=$(tar xf "$tar_file" "${board_dir%/}/kernel" -O | dd bs=1 skip=32 count=4 2>/dev/null | hexdump -v -e '4/1 "%02x"')
	[ "$magic" = "27051956" ] || {
		echo "Invalid image: kernel missing legacy uImage header"
		return 1
	}
	klen=$(tar xf "$tar_file" "${board_dir%/}/kernel" -O | wc -c)
	[ "$klen" -gt 96 ] && [ "$klen" -le "$H196A_KERNEL_EXTENT" ] || {
		echo "Invalid image: kernel length $klen out of range"
		return 1
	}

	magic=$(tar xf "$tar_file" "${board_dir%/}/root" -O | dd bs=4 count=1 2>/dev/null | hexdump -v -e '4/1 "%02x"')
	[ "$magic" = "68737173" ] || {
		echo "Invalid image: rootfs is not SquashFS"
		return 1
	}
	rlen=$(tar xf "$tar_file" "${board_dir%/}/root" -O | wc -c)
	[ $((H196A_KERNEL_EXTENT + rlen + 4 * H196A_EBS)) -le "$H196A_SLOT_SIZE" ] || {
		echo "Invalid image: kernel+rootfs leaves insufficient space for header and rootfs_data"
		return 1
	}

	return 0
}

h196a_do_upgrade() {
	local tar_file="$1"
	local board_dir fw_idx fw_off act_ser peer_ser new_ser
	local kfile=/tmp/h196a-k.bin rfile=/tmp/h196a-r.bin hfile=/tmp/h196a-hdr.bin
	local hblk=/tmp/h196a-hblk.bin fullfile=/tmp/h196a-slot.bin
	local kpad_size=$((H196A_KERNEL_EXTENT))
	local rsize rpad_size rpad_rem body_size new_data_off remain_eb

	h196a_check_image "$tar_file" || exit 1
	board_dir=$(tar tf "$tar_file" | grep -m 1 '^sysupgrade-.*/$')
	fw_idx=$(find_mtd_index firmware)
	fw_off=$(cat /sys/class/mtd/mtd"$fw_idx"/offset)

	act_ser=$(h196a_read_slot_serial header)
	peer_ser=$(h196a_read_slot_serial peer_slot)
	[ -n "$act_ser" ] || act_ser=1
	[ -n "$peer_ser" ] || peer_ser=1
	new_ser=$act_ser
	[ "$peer_ser" -gt "$new_ser" ] && new_ser=$peer_ser
	new_ser=$((new_ser + 1))

	# Extract kernel (padded with 0x00 to 4 MiB) and rootfs (padded with 0xff to 128 KiB)
	dd if=/dev/zero bs=4096 count=1024 of="$kfile" 2>/dev/null
	tar xf "$tar_file" "${board_dir%/}/kernel" -O | dd of="$kfile" conv=notrunc 2>/dev/null

	tar xf "$tar_file" "${board_dir%/}/root" -O > "$rfile"
	rsize=$(wc -c < "$rfile")
	rpad_size=$(( ((rsize + H196A_EBS - 1) / H196A_EBS) * H196A_EBS ))
	rpad_rem=$((rpad_size - rsize))
	if [ "$rpad_rem" -gt 0 ]; then
		dd if=/dev/zero bs="$rpad_rem" count=1 2>/dev/null | tr '\000' '\377' >> "$rfile"
	fi
	body_size=$((kpad_size + rpad_size))
	new_data_off=$((body_size + H196A_EBS))
	remain_eb=$(( (H196A_SLOT_SIZE - new_data_off) / H196A_EBS ))

	# Copy existing 512-byte active header template and update extents/CRCs/serial
	local hdr_dev=/dev/mtd$(find_mtd_index header)
	h196a_read_hdr_at "$hdr_dev" 0 "$hfile" || {
		echo "Failed to read active slot header; refusing to write"
		exit 1
	}
	h196a_verify_hdr_file "$hfile" || {
		echo "Active slot header CRC/magic invalid; refusing to write"
		exit 1
	}

	h196a_u32le "$body_size" | h196a_put "$hfile" $((0x30))
	h196a_u32le $((kpad_size - 32)) | h196a_put "$hfile" $((0x34))
	h196a_u32le $((0x234)) | h196a_put "$hfile" $((0x38))
	tail -c +33 "$kfile" | h196a_crc32_le | h196a_put "$hfile" $((0x3c))
	h196a_u32le "$rpad_size" | h196a_put "$hfile" $((0x40))
	h196a_u32le $((0x214 + kpad_size)) | h196a_put "$hfile" $((0x44))
	cat "$rfile" | h196a_crc32_le | h196a_put "$hfile" $((0x48))
	h196a_u32le 0 | h196a_put "$hfile" $((0x8c))
	h196a_u32le "$fw_off" | h196a_put "$hfile" $((0x1f0))
	h196a_u32le "$new_ser" | h196a_put "$hfile" $((0x1f4))
	h196a_u32le 1 | h196a_put "$hfile" $((0x1f8))
	dd if="$hfile" bs=1 count=$((0xa4)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0xa4))
	dd if="$hfile" bs=1 count=$((0x1fc)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0x1fc))

	h196a_verify_hdr_file "$hfile" || {
		echo "Generated header failed CRC self-check; refusing to write"
		exit 1
	}

	# Pad 512-byte header to full 128 KiB eraseblock with 0xff
	cat "$hfile" > "$hblk"
	dd if=/dev/zero bs=$((H196A_EBS - 512)) count=1 2>/dev/null | tr '\000' '\377' >> "$hblk"

	# 1. Invalidate active header first so power loss falls back to stock peer_slot
	mtd erase header || exit 1

	# 2. Erase the NEW trailing rootfs_data region inside active firmware slot
	#    (never erase the running kernel's stale rootfs_data partition, which may
	#    overlap the new rootfs/header when the upgraded rootfs grows).
	if [ "$remain_eb" -gt 0 ]; then
		flash_erase -q "/dev/mtd${fw_idx}" "$new_data_off" "$remain_eb" || exit 1
	fi

	# 3. Write kernel + rootfs + 128 KiB header block; if a sysupgrade config
	#    backup exists, append JFFS2_EOF at new_data_off so mtd -s -j injects
	#    /sysupgrade.tgz cleanly at the exact start of the new rootfs_data.
	cat "$kfile" "$rfile" "$hblk" > "$fullfile"
	if [ -n "$UPGRADE_BACKUP" ] && [ -f "$UPGRADE_BACKUP" ]; then
		printf '\336\255\300\336' >> "$fullfile"
		mtd -s "$new_data_off" -j "$UPGRADE_BACKUP" write "$fullfile" firmware || exit 1
	else
		mtd write "$fullfile" firmware || exit 1
	fi
}

platform_check_image() {
	case "$(board_name)" in
	zte,zxhn-h196a-v9)
		h196a_check_image "$1"
		return $?
		;;
	esac
	return 1
}

platform_do_upgrade() {
	case "$(board_name)" in
	zte,zxhn-h196a-v9)
		h196a_do_upgrade "$1"
		;;
	*)
		default_do_upgrade "$1"
		;;
	esac
}
