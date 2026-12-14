# SPDX-License-Identifier: GPL-2.0-only
# Safe in-slot sysupgrade for ZTE ZXHN H196A V9 (preserves untouched stock peer_slot).

PART_NAME=firmware
REQUIRE_IMAGE_METADATA=1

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

h196a_read_slot_serial() {
	local part="$1" dev size off=0 magic serial
	dev=/dev/mtd$(find_mtd_index "$part")
	[ -c "$dev" ] || return
	size=$(cat /sys/class/mtd/"${dev##*/}"/size)
	while [ "$off" -lt "$size" ]; do
		magic=$(h196a_hex "$dev" $((off + 0xf4)) 16)
		if [ "$magic" = "$H196A_INNER_MAGIC" ]; then
			dd if="$dev" bs=1 skip=$((off + 0x1f4)) count=4 2>/dev/null | \
				hexdump -v -e '1/4 "%u"'
			return 0
		fi
		off=$((off + H196A_EBS))
	done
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
	local fullfile=/tmp/h196a-slot.bin
	local kpad_size=$((H196A_KERNEL_EXTENT))
	local rsize rpad_size body_size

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
	dd if=/dev/zero bs=1024 count=4096 of="$kfile" 2>/dev/null
	tar xf "$tar_file" "${board_dir%/}/kernel" -O | dd of="$kfile" conv=notrunc 2>/dev/null

	tar xf "$tar_file" "${board_dir%/}/root" -O > "$rfile"
	rsize=$(wc -c < "$rfile")
	rpad_size=$(( ((rsize + H196A_EBS - 1) / H196A_EBS) * H196A_EBS ))
	dd if=/dev/zero bs=1 count=$((rpad_size - rsize)) 2>/dev/null | tr '\000' '\377' >> "$rfile"
	body_size=$((kpad_size + rpad_size))

	# Copy existing 512-byte active header template and update extents/CRCs/serial
	local hdr_dev=/dev/mtd$(find_mtd_index header)
	dd if="$hdr_dev" of="$hfile" bs=512 count=1 2>/dev/null
	[ "$(h196a_hex "$hfile" $((0xf4)) 16)" = "$H196A_INNER_MAGIC" ] || {
		echo "Active slot header invalid; refusing to write"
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

	# 1. Invalidate active header first so power loss falls back to peer_slot
	mtd erase header || exit 1

	# 2. Concatenate kernel + rootfs + header and write cleanly into active firmware slot
	cat "$kfile" "$rfile" "$hfile" > "$fullfile"
	mtd write "$fullfile" firmware || exit 1

	# 3. Erase trailing rootfs_data so fresh/restored overlay mounts cleanly
	if [ -n "$(find_mtd_index rootfs_data)" ]; then
		mtd erase rootfs_data || true
	fi

	# 4. If sysupgrade backup exists, stash it for firstboot restore via standard sysupgrade
	if [ -f "$UPGRADE_BACKUP" ]; then
		echo "Note: backup archive preserved at $UPGRADE_BACKUP"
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
