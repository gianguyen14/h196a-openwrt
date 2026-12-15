#!/bin/sh
# Run from a test console. Do not print serials, MACs, IPs, SSIDs, or raw flash.
set -eu
compatible=/proc/device-tree/compatible
if [ ! -r "$compatible" ] || ! tr '\000' '\n' < "$compatible" | grep -Fxq zte,zxhn-h196a-v9; then
	echo 'Unknown board. Expected zte,zxhn-h196a-v9.' >&2
	exit 1
fi
printf 'kernel=%s arch=%s\n' "$(uname -r)" "$(uname -m)"
awk '/^MemTotal:|^MemAvailable:/ {print $1, $2, $3}' /proc/meminfo
printf 'online_cpus=%s\n' "$(cat /sys/devices/system/cpu/online)"
awk '$2=="/" {print "root_type=" $3}' /proc/mounts
unsafe=0
count=0
seen=" "
for dir in /sys/class/mtd/mtd[0-9]*; do
	[ -r "$dir/name" ] || continue
	case "${dir##*/}" in *ro) continue ;; esac
	name=$(cat "$dir/name")
	flags=$(cat "$dir/flags")
	case "$name" in
	bootloader|tag|wifi|usercfg|defcfg|slot_a|slot_b)
		case "$seen" in *" $name "*) unsafe=1 ;; esac
		seen="$seen$name "
		;;
	*) name=unexpected; unsafe=1 ;;
	esac
	case "$flags" in
	0x?*) [ $((flags & 1024)) -eq 0 ] || unsafe=1 ;;
	*) unsafe=1 ;;
	esac
	printf '%s name=%s size=%s erase=%s flags=%s bad_blocks=%s\n' \
		"${dir##*/}" "$name" "$(cat "$dir/size")" "$(cat "$dir/erasesize")" \
		"$flags" "$(cat "$dir/bad_blocks" 2>/dev/null || echo unknown)"
	count=$((count + 1))
done
printf 'mtd_count=%s\n' "$count"
for port in wan lan1 lan2 lan3; do
	if [ -r "/sys/class/net/$port/operstate" ]; then
		printf '%s=%s\n' "$port" "$(cat "/sys/class/net/$port/operstate")"
	else
		printf '%s=absent\n' "$port"
	fi
done
for dev in /sys/bus/pci/devices/*; do
	[ -r "$dev/vendor" ] || continue
	printf 'pci=%s:%s\n' "$(cat "$dev/vendor")" "$(cat "$dev/device")"
done
radios=0
for dev in /sys/class/ieee80211/phy*; do
	[ -d "$dev" ] && radios=$((radios + 1))
done
printf 'radio_count=%s\n' "$radios"
case "${1:-}" in
r0) [ "$count" -eq 0 ] || unsafe=1 ;;
full) [ "$count" -eq 7 ] || unsafe=1 ;;
*) echo 'Specify r0 or full.' >&2; exit 2 ;;
esac
if [ "$unsafe" -ne 0 ]; then
	echo 'STOP: unexpected MTD layout or writable device. Do not write flash.' >&2
	exit 1
fi
echo 'Observed MTD count and flags match the selected test profile.'
