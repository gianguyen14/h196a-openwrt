# SPDX-License-Identifier: GPL-2.0-only
# Experimental in-slot sysupgrade for ZTE ZXHN H196A V9 (preserves untouched stock peer_slot).

PART_NAME=firmware
REQUIRE_IMAGE_METADATA=1
RAMFS_COPY_BIN="/usr/bin/head /usr/bin/tr /usr/sbin/nanddump /usr/sbin/nandwrite /usr/sbin/ubidetach"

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

# Only support the known 2 KiB NAND layout. Do not infer physical offsets
# from logical image lengths if there are bad blocks or missing sysfs data.
h196a_mtd_attr() {
	local idx
	idx=$(find_mtd_index "$1")
	case "$idx" in ''|*[!0-9]*) return 1 ;; esac
	[ -c "/dev/mtd$idx" ] || return 1
	cat "/sys/class/mtd/mtd$idx/$2"
}

h196a_layout() {
	local active peer hdr part flags
	active=$(h196a_mtd_attr firmware offset) || return 1
	peer=$(h196a_mtd_attr peer_slot offset) || return 1
	case "$active:$peer" in
	7340032:33554432|33554432:7340032) ;;
	*) return 1 ;;
	esac
	hdr=$(h196a_mtd_attr header offset) || return 1
	case "$hdr" in ''|*[!0-9]*) return 1 ;; esac
	[ "$hdr" -ge $((active + H196A_KERNEL_EXTENT + H196A_EBS)) ] &&
		[ "$hdr" -le $((active + H196A_SLOT_SIZE - H196A_EBS)) ] &&
		[ $((hdr % H196A_EBS)) -eq 0 ] || return 1
	[ "$(h196a_mtd_attr header size)" = "$H196A_EBS" ] || return 1
	for part in firmware peer_slot; do
		[ "$(h196a_mtd_attr "$part" size)" = "$H196A_SLOT_SIZE" ] || return 1
	done
	for part in firmware header peer_slot; do
		[ "$(h196a_mtd_attr "$part" erasesize)" = "$H196A_EBS" ] || return 1
		[ "$(h196a_mtd_attr "$part" writesize)" = 2048 ] || return 1
		# Writable firmware/header must have 0 bad blocks so logical write offsets
		# match physical offsets; read-only peer_slot is scanned with --bb=skipbad
		# and commonly carries 1+ factory bad blocks on real SPI-NAND.
		[ "$part" = peer_slot ] || [ "$(h196a_mtd_attr "$part" bad_blocks)" = 0 ] || return 1
		flags=$(h196a_mtd_attr "$part" flags) || return 1
		[ -n "$flags" ] || return 1
		case "$part" in
		peer_slot) [ $((flags & 1024)) -eq 0 ] || return 1 ;;
		*) [ $((flags & 1024)) -ne 0 ] || return 1 ;;
		esac
	done
	return 0
}

h196a_read_hdr_at() {
	local dev="$1" off="$2" out="$3"
	# nanddump can round a short request up to the NAND page size.
	nanddump -q -l 2048 -s "$off" --bb=skipbad -f "$out.page" "$dev" 2>/dev/null || return 1
	[ "$(wc -c < "$out.page")" -eq 2048 ] || return 1
	dd if="$out.page" of="$out" bs=512 count=1 2>/dev/null || return 1
	rm -f "$out.page"
	[ "$(wc -c < "$out")" -eq 512 ]
}

h196a_verify_hdr_cspboot() {
	# Match real H196A V9 cspboot (pdt_getimgindex): flag==0, 16B inner magic, crc1.
	# Factory-programmed stock Slot A units carry valid crc1 with stale crc2.
	local f="$1" flag magic exp_c1 got_c1
	flag=$(h196a_hex "$f" 4 4)
	[ "$flag" = "00000000" ] || return 1
	magic=$(h196a_hex "$f" $((0xf4)) 16)
	[ "$magic" = "$H196A_INNER_MAGIC" ] || return 1
	exp_c1=$(h196a_hex "$f" $((0xa4)) 4)
	got_c1=$(dd if="$f" bs=1 count=$((0xa4)) 2>/dev/null | h196a_crc32_le | hexdump -v -e '1/1 "%02x"')
	[ "$exp_c1" = "$got_c1" ] || return 1
	return 0
}

h196a_verify_hdr_file() {
	local f="$1" exp_c2 got_c2
	h196a_verify_hdr_cspboot "$f" || return 1
	exp_c2=$(h196a_hex "$f" $((0x1fc)) 4)
	got_c2=$(dd if="$f" bs=1 count=$((0x1fc)) 2>/dev/null | h196a_crc32_le | hexdump -v -e '1/1 "%02x"')
	[ "$exp_c2" = "$got_c2" ] || return 1
	return 0
}

h196a_read_slot_serial() {
	local part="$1" dev size off=0 tmp=/tmp/h196a-probe.$$.hdr
	dev=/dev/mtd$(find_mtd_index "$part")
	[ -c "$dev" ] || return 1
	size=$(cat /sys/class/mtd/"${dev##*/}"/size)
	while [ "$off" -lt "$size" ]; do
		h196a_read_hdr_at "$dev" "$off" "$tmp" || return 1
		if h196a_verify_hdr_cspboot "$tmp"; then
			dd if="$tmp" bs=1 skip=$((0x1f4)) count=4 2>/dev/null | \
				hexdump -v -e '1/4 "%u"'
			rm -f "$tmp"
			return 0
		fi
		off=$((off + H196A_EBS))
	done
	rm -f "$tmp"
	return 1
}

h196a_next_serial() {
	local a="$1" b="$2"
	case "$a" in ''|*[!0-9]*) return 1 ;; esac
	case "$b" in ''|*[!0-9]*) return 1 ;; esac
	[ "$a" -gt 0 ] && [ "$b" -gt 0 ] &&
		[ "$a" -gt "$b" ] && [ "$a" -lt 4294967294 ] || return 1
	echo $((a + 1))
}

h196a_check_image() {
	local tar_file="$1" board_dir magic klen rlen

	[ "$#" -eq 1 ] || return 1
	[ "$(get_magic_long "$tar_file")" = "73797375" ] || {
		echo "Invalid image: expected sysupgrade tar archive"
		return 1
	}

	h196a_layout || {
		echo "Unexpected or unreadable firmware/header/peer geometry, flags or bad blocks"
		return 1
	}

	board_dir=$(tar tf "$tar_file" | grep '^sysupgrade-.*/$')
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

h196a_verify_slot_readback() {
	local fw_dev="$1" kpad_size="$2" rpad_size="$3" hfile="$4"
	local body_size=$((kpad_size + rpad_size))
	local rb_hdr=/tmp/h196a-rb.$$.hdr
	local want_k want_r want_c1 want_c2 got_k got_r got_c1 got_c2

	want_k=$(h196a_hex "$hfile" $((0x3c)) 4) || return 1
	want_r=$(h196a_hex "$hfile" $((0x48)) 4) || return 1
	want_c1=$(h196a_hex "$hfile" $((0xa4)) 4) || return 1
	want_c2=$(h196a_hex "$hfile" $((0x1fc)) 4) || return 1

	got_k=$(nanddump -q --bb=skipbad -s 0 -l "$kpad_size" "$fw_dev" 2>/dev/null | \
		tail -c +33 | h196a_crc32_le | hexdump -v -e '1/1 "%02x"') || return 1
	[ "$got_k" = "$want_k" ] || {
		echo "READ-BACK FAILED: kernel CRC mismatch (got=$got_k want=$want_k)" >&2
		return 1
	}

	got_r=$(nanddump -q --bb=skipbad -s "$kpad_size" -l "$rpad_size" "$fw_dev" 2>/dev/null | \
		h196a_crc32_le | hexdump -v -e '1/1 "%02x"') || return 1
	[ "$got_r" = "$want_r" ] || {
		echo "READ-BACK FAILED: rootfs CRC mismatch (got=$got_r want=$want_r)" >&2
		return 1
	}

	h196a_read_hdr_at "$fw_dev" "$body_size" "$rb_hdr" || {
		rm -f "$rb_hdr"
		echo "READ-BACK FAILED: unable to read written slot header" >&2
		return 1
	}
	if ! h196a_verify_hdr_file "$rb_hdr"; then
		rm -f "$rb_hdr"
		echo "READ-BACK FAILED: written slot header CRC/magic invalid" >&2
		return 1
	fi
	got_c1=$(h196a_hex "$rb_hdr" $((0xa4)) 4) || { rm -f "$rb_hdr"; return 1; }
	got_c2=$(h196a_hex "$rb_hdr" $((0x1fc)) 4) || { rm -f "$rb_hdr"; return 1; }
	rm -f "$rb_hdr"
	[ "$got_c1" = "$want_c1" ] && [ "$got_c2" = "$want_c2" ] || {
		echo "READ-BACK FAILED: written slot header CRC mismatch" >&2
		return 1
	}
	return 0
}

h196a_write_and_verify() {
	local fw_idx="$1" fullfile="$2" kpad_size="$3" rpad_size="$4"
	local body_size="$5" new_data_off="$6" remain_eb="$7" hfile="$8"
	local bkpfile="${9:-}"
	local fw_dev="/dev/mtd${fw_idx}"
	local data_idx attempt=1 rc

	data_idx=$(find_mtd_index rootfs_data 2>/dev/null || true)
	if [ -n "$data_idx" ] && command -v ubidetach >/dev/null 2>&1; then
		ubidetach -m "$data_idx" 2>/dev/null || true
	fi

	while [ "$attempt" -le 2 ]; do
		if [ "$attempt" -eq 2 ]; then
			flash_erase -q "$fw_dev" "$body_size" 1 2>/dev/null || true
		fi
		mtd erase header || return 1
		flash_erase -q "$fw_dev" "$new_data_off" "$remain_eb" || return 1
		rc=0
		mtd write "$fullfile" firmware || rc=$?
		if [ "$rc" -eq 0 ] && h196a_verify_slot_readback "$fw_dev" "$kpad_size" "$rpad_size" "$hfile"; then
			if [ -n "$bkpfile" ] && [ -s "$bkpfile" ]; then
				nandwrite -q -p -s "$new_data_off" "$fw_dev" "$bkpfile" || {
					echo "WARNING: failed to stage sysupgrade backup at new_data_off; continuing with clean UBIFS" >&2
				}
			fi
			return 0
		fi
		if [ "$attempt" -eq 1 ]; then
			echo "READ-BACK WARNING: write/verify attempt 1 failed; retrying once from RAM..." >&2
		fi
		attempt=$((attempt + 1))
	done

	echo "READ-BACK FAILED: new slot CRC mismatch after retry — erasing new header so cspboot falls back to stock peer_slot" >&2
	flash_erase -q "$fw_dev" "$body_size" 1 2>/dev/null || true
	mtd erase header 2>/dev/null || true
	return 1
}

h196a_do_upgrade() {
	local tar_file="$1"
	local board_dir fw_idx fw_off act_ser peer_ser new_ser tool
	local kfile=/tmp/h196a-k.bin rfile=/tmp/h196a-r.bin hfile=/tmp/h196a-hdr.bin
	local hblk=/tmp/h196a-hblk.bin fullfile=/tmp/h196a-slot.bin bkpfile=""
	local kpad_size=$((H196A_KERNEL_EXTENT))
	local rsize rpad_size rpad_rem body_size new_data_off remain_eb bkp_len

	set -o pipefail || exit 1
	for tool in nanddump nandwrite mtd flash_erase head tr; do
		command -v "$tool" >/dev/null || exit 1
	done
	h196a_check_image "$tar_file" || exit 1
	board_dir=$(tar tf "$tar_file" | grep '^sysupgrade-.*/$')
	fw_idx=$(find_mtd_index firmware)
	fw_off=$(h196a_mtd_attr firmware offset) || exit 1

	act_ser=$(h196a_read_slot_serial header) || exit 1
	peer_ser=$(h196a_read_slot_serial peer_slot) || exit 1
	new_ser=$(h196a_next_serial "$act_ser" "$peer_ser") || {
		echo "Missing, ambiguous or exhausted slot serials"
		exit 1
	}

	# Extract kernel (padded with 0x00 to 4 MiB) and rootfs (padded with 0xff to 128 KiB)
	dd if=/dev/zero bs=4096 count=1024 of="$kfile" 2>/dev/null || exit 1
	tar xf "$tar_file" "${board_dir%/}/kernel" -O | dd of="$kfile" conv=notrunc 2>/dev/null || exit 1

	tar xf "$tar_file" "${board_dir%/}/root" -O > "$rfile" || exit 1
	[ "$(wc -c < "$kfile")" -eq "$kpad_size" ] || exit 1
	rsize=$(wc -c < "$rfile") || exit 1
	rpad_size=$(( ((rsize + H196A_EBS - 1) / H196A_EBS) * H196A_EBS ))
	rpad_rem=$((rpad_size - rsize))
	if [ "$rpad_rem" -gt 0 ]; then
		dd if=/dev/zero bs="$rpad_rem" count=1 2>/dev/null | tr '\000' '\377' >> "$rfile" || exit 1
	fi
	[ "$(wc -c < "$rfile")" -eq "$rpad_size" ] || exit 1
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

	h196a_u32le "$body_size" | h196a_put "$hfile" $((0x30)) || exit 1
	h196a_u32le $((kpad_size - 32)) | h196a_put "$hfile" $((0x34)) || exit 1
	h196a_u32le $((0x234)) | h196a_put "$hfile" $((0x38)) || exit 1
	tail -c +33 "$kfile" | h196a_crc32_le | h196a_put "$hfile" $((0x3c)) || exit 1
	h196a_u32le "$rpad_size" | h196a_put "$hfile" $((0x40)) || exit 1
	h196a_u32le $((0x214 + kpad_size)) | h196a_put "$hfile" $((0x44)) || exit 1
	cat "$rfile" | h196a_crc32_le | h196a_put "$hfile" $((0x48)) || exit 1
	h196a_u32le 0 | h196a_put "$hfile" $((0x8c)) || exit 1
	h196a_u32le "$fw_off" | h196a_put "$hfile" $((0x1f0)) || exit 1
	h196a_u32le "$new_ser" | h196a_put "$hfile" $((0x1f4)) || exit 1
	h196a_u32le 1 | h196a_put "$hfile" $((0x1f8)) || exit 1
	dd if="$hfile" bs=1 count=$((0xa4)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0xa4)) || exit 1
	dd if="$hfile" bs=1 count=$((0x1fc)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0x1fc)) || exit 1

	h196a_verify_hdr_file "$hfile" || {
		echo "Generated header failed CRC self-check; refusing to write"
		exit 1
	}

	# Pad 512-byte header to full 128 KiB eraseblock with 0xff
	cat "$hfile" > "$hblk" || exit 1
	dd if=/dev/zero bs=$((H196A_EBS - 512)) count=1 2>/dev/null | tr '\000' '\377' >> "$hblk" || exit 1

	# Finish staging before the first destructive operation. A short tmpfs
	# write, missing backup, or changed layout must leave both slots intact.
	[ "$(wc -c < "$hblk")" -eq "$H196A_EBS" ] || exit 1
	cat "$kfile" "$rfile" "$hblk" > "$fullfile" || exit 1
	[ "$(wc -c < "$fullfile")" -eq "$new_data_off" ] || exit 1
	if [ -n "$UPGRADE_BACKUP" ]; then
		[ -s "$UPGRADE_BACKUP" ] || exit 1
		bkp_len=$(wc -c < "$UPGRADE_BACKUP") || exit 1
		[ "$bkp_len" -gt 0 ] && [ "$bkp_len" -le 4194304 ] && \
			[ "$bkp_len" -le $(((remain_eb - 2) * H196A_EBS)) ] || exit 1
		bkpfile=/tmp/h196a-bkp.bin
		{
			printf '\336\255\300\336'
			h196a_u32le "$bkp_len"
			h196a_crc32_le < "$UPGRADE_BACKUP"
			cat "$UPGRADE_BACKUP"
		} > "$bkpfile" || exit 1
		[ "$(wc -c < "$bkpfile")" -eq $((bkp_len + 12)) ] || exit 1
	fi
	h196a_layout || exit 1
	[ "$(h196a_mtd_attr firmware offset)" = "$fw_off" ] || exit 1
	[ "$(find_mtd_index firmware)" = "$fw_idx" ] || exit 1
	h196a_write_and_verify "$fw_idx" "$fullfile" "$kpad_size" "$rpad_size" \
		"$body_size" "$new_data_off" "$remain_eb" "$hfile" "$bkpfile" || exit 1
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
		echo "Unsupported board, refusing to write" >&2
		exit 1
		;;
	esac
}
