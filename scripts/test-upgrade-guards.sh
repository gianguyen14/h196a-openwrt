#!/bin/sh
# These tests never open /dev/mtd* or invoke a real upgrade.
set -eu
. ./target/base-files/lib/upgrade/platform.sh
h196a_mtd_attr() {
	if [ "$1.$2" = "$override" ]; then
		[ -n "$replacement" ] || return 1
		echo "$replacement"
		return 0
	fi
	case "$1.$2" in
		firmware.offset) echo "$mock_active" ;;
		peer_slot.offset) echo "$mock_peer" ;;
		header.offset) echo $((mock_active + 0x900000)) ;;
		header.size|*.erasesize) echo 131072 ;;
		*.size) echo 26214400 ;;
		*.writesize) echo 2048 ;;
		*.bad_blocks) echo 0 ;;
		peer_slot.flags) echo 0x800 ;;
		*.flags) echo 0xc00 ;;
		*) return 1 ;;
	esac
}
reject() {
	if "$@"; then
		echo "Unexpected acceptance: $* $override $replacement" >&2
		exit 1
	fi
}
test_layout() {
	mock_active=$1
	mock_peer=$2
	override=
	replacement=
	h196a_layout
	for attr in peer_slot.offset firmware.size header.offset header.size firmware.erasesize \
		peer_slot.writesize header.bad_blocks firmware.bad_blocks \
		peer_slot.flags firmware.flags header.flags; do
		override=$attr
		replacement=
		reject h196a_layout
		replacement=1
		[ "$attr" != peer_slot.flags ] || replacement=0xc00
		reject h196a_layout
	done
	# Read-only peer_slot commonly has 1+ factory bad blocks on real SPI-NAND;
	# it is never written and is scanned with --bb=skipbad, so layout must pass.
	override=peer_slot.bad_blocks
	replacement=1
	h196a_layout
	override=
	replacement=
	# Two different partition names pointing to the same region must fail.
	override=peer_slot.offset
	replacement=$mock_active
	reject h196a_layout
}
test_layout 7340032 33554432
test_layout 33554432 7340032
[ "$(h196a_next_serial 2 1)" = 3 ]
reject h196a_next_serial '' 1
reject h196a_next_serial 2 ''
reject h196a_next_serial invalid 1
reject h196a_next_serial 2 2
reject h196a_next_serial 1 2
reject h196a_next_serial 2 0
reject h196a_next_serial 4294967294 1
reject h196a_next_serial 4294967295 1

# --- Mocked read-back verify & retry tests (never opens /dev/mtd*) ---
if ! command -v hexdump >/dev/null 2>&1; then
	hexdump() {
		case "$*" in
		*'%u'*) od -An -tu4 -v | tr -d ' \t\n' ;;
		*) od -An -tx1 -v | tr -d ' \t\n' ;;
		esac
	}
fi
tdir=$(mktemp -d)
trap 'rm -rf "$tdir"' EXIT

kfile="$tdir/k.bin"
rfile="$tdir/r.bin"
hfile="$tdir/h.bin"
hblk="$tdir/hblk.bin"
fullfile="$tdir/full.bin"
mock_mtd="$tdir/mock_mtd.bin"
mock_log="$tdir/mock.log"
corrupt_state="$tdir/corrupt_state"

# Build synthetic 2 KiB kernel + 2 KiB rootfs + 2 KiB header block (6 KiB total)
dd if=/dev/zero bs=2048 count=1 of="$kfile" 2>/dev/null
printf '33333333cccccccc88888888ddddddddMOCKKERNELPAYLOAD' | dd of="$kfile" conv=notrunc 2>/dev/null
dd if=/dev/zero bs=2048 count=1 of="$rfile" 2>/dev/null
printf 'hsqsMOCKROOTFSPAYLOAD' | dd of="$rfile" conv=notrunc 2>/dev/null
dd if=/dev/zero bs=512 count=1 of="$hfile" 2>/dev/null
# Write 16-byte H196A_INNER_MAGIC at 0xf4
printf '\063\063\063\063\146\146\146\146\231\231\231\231\314\314\314\314' | h196a_put "$hfile" $((0xf4))
tail -c +33 "$kfile" | h196a_crc32_le | h196a_put "$hfile" $((0x3c))
cat "$rfile" | h196a_crc32_le | h196a_put "$hfile" $((0x48))
h196a_u32le 3 | h196a_put "$hfile" $((0x1f4))
dd if="$hfile" bs=1 count=$((0xa4)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0xa4))
dd if="$hfile" bs=1 count=$((0x1fc)) 2>/dev/null | h196a_crc32_le | h196a_put "$hfile" $((0x1fc))
h196a_verify_hdr_file "$hfile"
cat "$hfile" > "$hblk"
dd if=/dev/zero bs=1536 count=1 2>/dev/null | tr '\000' '\377' >> "$hblk"
cat "$kfile" "$rfile" "$hblk" > "$fullfile"

mtd() {
	echo "mtd $*" >> "$mock_log"
	case "$1" in
	erase)
		return 0
		;;
	write)
		cp "$2" "$mock_mtd"
		return 0
		;;
	-s)
		# mtd -s <off> -j <backup> write <file> firmware
		cp "$6" "$mock_mtd"
		return 0
		;;
	esac
	return 1
}

flash_erase() {
	echo "flash_erase $*" >> "$mock_log"
	# flash_erase -q <dev> <off> <cnt>
	if [ "$3" = "4096" ] && [ -f "$mock_mtd" ]; then
		dd if=/dev/zero bs=2048 count=1 2>/dev/null | tr '\000' '\377' | \
			dd of="$mock_mtd" bs=1 seek=4096 conv=notrunc 2>/dev/null
	fi
	return 0
}

nanddump() {
	local off=0 len=0 out=""
	while [ "$#" -gt 0 ]; do
		case "$1" in
		-q|--bb=*) shift ;;
		-s) off="$2"; shift 2 ;;
		-l) len="$2"; shift 2 ;;
		-f) out="$2"; shift 2 ;;
		*) shift ;;
		esac
	done
	local mode
	mode=$(cat "$corrupt_state")
	if [ "$mode" = "io_error" ]; then
		return 1
	fi
	dd if="$mock_mtd" bs=1 skip="$off" count="$len" of="$tdir/nd.tmp" 2>/dev/null
	if [ "$mode" = "flip_once_rootfs" ] && [ "$off" -eq 2048 ]; then
		printf '\377' | dd of="$tdir/nd.tmp" bs=1 seek=16 conv=notrunc 2>/dev/null
		echo "none" > "$corrupt_state"
	elif [ "$mode" = "flip_always_kernel" ] && [ "$off" -eq 0 ]; then
		printf '\377' | dd of="$tdir/nd.tmp" bs=1 seek=40 conv=notrunc 2>/dev/null
	elif [ "$mode" = "flip_header" ] && [ "$off" -eq 4096 ]; then
		printf '\377' | dd of="$tdir/nd.tmp" bs=1 seek=16 conv=notrunc 2>/dev/null
	fi
	if [ -n "$out" ]; then
		mv "$tdir/nd.tmp" "$out"
	else
		cat "$tdir/nd.tmp"
		rm -f "$tdir/nd.tmp"
	fi
	return 0
}

UPGRADE_BACKUP=

# Case 1: clean write passes on attempt 1
: > "$mock_log"
echo "none" > "$corrupt_state"
h196a_write_and_verify 5 "$fullfile" 2048 2048 4096 6144 1 "$hfile"
[ "$(grep -c '^mtd write ' "$mock_log")" -eq 1 ]
! grep -q '^flash_erase -q /dev/mtd5 4096 1$' "$mock_log"

# Case 2: 1-bit flip in rootfs on attempt 1 -> automatic retry succeeds on attempt 2
: > "$mock_log"
echo "flip_once_rootfs" > "$corrupt_state"
h196a_write_and_verify 5 "$fullfile" 2048 2048 4096 6144 1 "$hfile" 2>/dev/null
[ "$(grep -c '^mtd write ' "$mock_log")" -eq 2 ]
grep -q '^flash_erase -q /dev/mtd5 4096 1$' "$mock_log"

# Case 3: persistent 1-bit flip in kernel -> fails after retry and erases new header block
: > "$mock_log"
echo "flip_always_kernel" > "$corrupt_state"
if h196a_write_and_verify 5 "$fullfile" 2048 2048 4096 6144 1 "$hfile" 2>/dev/null; then
	echo "Unexpected acceptance on persistent kernel bitflip" >&2
	exit 1
fi
[ "$(grep -c '^mtd write ' "$mock_log")" -eq 2 ]
[ "$(grep -c '^flash_erase -q /dev/mtd5 4096 1$' "$mock_log")" -eq 2 ]
# Verify new header at 4096 was actually erased to 0xff (not valid for cspboot)
dd if="$mock_mtd" bs=1 skip=4096 count=512 of="$tdir/erased.hdr" 2>/dev/null
reject h196a_verify_hdr_cspboot "$tdir/erased.hdr"

# Case 4 & 5: header corruption and nanddump I/O failure rejected cleanly
cp "$fullfile" "$mock_mtd"
echo "flip_header" > "$corrupt_state"
reject h196a_verify_slot_readback /dev/mtd5 2048 2048 "$hfile" 2>/dev/null
echo "io_error" > "$corrupt_state"
reject h196a_verify_slot_readback /dev/mtd5 2048 2048 "$hfile" 2>/dev/null

# --- Mocked trial-boot auto-revert & WPS commit tests ---
troot="$tdir/trialroot"
tled="$tdir/led"
rts_log="$tdir/rts.log"
mock_rts="$tdir/mock-rts"
mkdir -p "$troot/etc" "$tled"
: > "$troot/etc/h196a-trial-armed"
printf 'none\n' > "$tled/trigger"
printf '0\n' > "$tled/brightness"
printf '0\n' > "$tled/delay_on"
printf '0\n' > "$tled/delay_off"
printf 'mtd6: 00020000 00020000 "header"\nmtd9: 01900000 00020000 "peer_slot"\n' > "$tdir/mtd.dual"
printf 'mtd5: 01900000 00020000 "slot_a"\nmtd6: 01900000 00020000 "slot_b"\n' > "$tdir/mtd.ram"
cat > "$mock_rts" <<EOF
#!/bin/sh
echo "RTS \$*" >> "$rts_log"
EOF
chmod +x "$mock_rts"

# Case 6: RAM-only MTD layout -> no-op
: > "$rts_log"
H196A_TRIAL_ROOT="$troot" H196A_TRIAL_TIMEOUT=0 H196A_TRIAL_PROC_MTD="$tdir/mtd.ram" \
	H196A_TRIAL_LED="$tled" H196A_TRIAL_RTS_BIN="$mock_rts" \
	sh ./target/base-files/usr/sbin/h196a-trial-daemon
[ ! -s "$rts_log" ]
[ "$(cat "$tled/trigger")" = "none" ]

# Case 7: armed + uncommitted + dual-slot MTD -> arms LED timer and calls zte-return-to-stock --confirm-erase
: > "$rts_log"
H196A_TRIAL_ROOT="$troot" H196A_TRIAL_TIMEOUT=0 H196A_TRIAL_PROC_MTD="$tdir/mtd.dual" \
	H196A_TRIAL_LED="$tled" H196A_TRIAL_RTS_BIN="$mock_rts" \
	sh ./target/base-files/usr/sbin/h196a-trial-daemon
[ "$(cat "$tled/trigger")" = "timer" ]
grep -Fxq "RTS --confirm-erase" "$rts_log"

# Case 8: WPS hook commits trial boot, clears LED, subsequent WPS passes through (rc=1), daemon becomes no-op
H196A_TRIAL_ROOT="$troot" H196A_TRIAL_LED="$tled" \
	H196A_TRIAL_KEEP_BIN="./target/base-files/usr/sbin/h196a-trial-keep" \
	sh ./target/base-files/etc/rc.wps/10-h196a-trial >/dev/null
[ -f "$troot/etc/h196a-trial-committed" ]
[ "$(cat "$tled/trigger")" = "none" ]
[ "$(cat "$tled/brightness")" = "0" ]
if H196A_TRIAL_ROOT="$troot" H196A_TRIAL_LED="$tled" \
	H196A_TRIAL_KEEP_BIN="./target/base-files/usr/sbin/h196a-trial-keep" \
	sh ./target/base-files/etc/rc.wps/10-h196a-trial >/dev/null; then
	echo "Expected WPS hook to return 1 after trial already committed" >&2
	exit 1
fi
: > "$rts_log"
H196A_TRIAL_ROOT="$troot" H196A_TRIAL_TIMEOUT=0 H196A_TRIAL_PROC_MTD="$tdir/mtd.dual" \
	H196A_TRIAL_LED="$tled" H196A_TRIAL_RTS_BIN="$mock_rts" \
	sh ./target/base-files/usr/sbin/h196a-trial-daemon
[ ! -s "$rts_log" ]
[ "$(cat "$tled/trigger")" = "none" ]

echo "PASS 52 layout checks, 9 serial checks, 5 read-back checks, and 4 trial-boot checks on simulated slots"
