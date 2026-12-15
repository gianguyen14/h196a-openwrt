#!/bin/sh
# These tests never open /dev/mtd* or invoke an upgrade.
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
		peer_slot.writesize header.bad_blocks firmware.bad_blocks peer_slot.bad_blocks \
		peer_slot.flags firmware.flags header.flags; do
		override=$attr
		replacement=
		reject h196a_layout
		replacement=1
		[ "$attr" != peer_slot.flags ] || replacement=0xc00
		reject h196a_layout
	done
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
echo "PASS 52 layout checks and 9 serial checks on simulated slots"
