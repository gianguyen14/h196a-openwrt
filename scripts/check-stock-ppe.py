"""Check selected PPE links in a private, extracted C8 tree. No module loading."""
import argparse
from pathlib import Path
import subprocess


def check(condition, reason):
    if not condition:
        raise SystemExit(reason)


def symbols(path):
    output = subprocess.check_output(['readelf', '-Ws', path], text=True)
    defined, imports = set(), set()
    for line in output.splitlines():
        fields = line.split()
        if len(fields) == 8 and fields[0].endswith(':'):
            (imports if fields[6] == 'UND' else defined).add(fields[7])
    check(b'vermagic=4.1.25 SMP mod_unload ARMv7' in path.read_bytes(), 'unexpected ABI')
    return defined, imports


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('extracted', type=Path)
folder = parser.parse_args().extracted
modules = folder / 'rootfs/kmodule'
switch = modules / 'switch.ko'
tm = modules / 'tm.ko'
driver, imports = symbols(switch)
hardware, _ = symbols(tm)
kernel = (folder / 'vmlinux.bin').read_bytes()
for name in ('npu_drv_create_flow', 'npu_drv_refresh_flow', 'npu_drv_delete_flow',
             'npu_ipv4_l3tcpup_cap', 'npu_ipv4_l3tcpdown_cap',
             'npu_ipv4_l3udpup_cap', 'npu_ipv4_l3udpdown_cap'):
    check(name in driver, 'missing switch symbol ' + name)
    print('switch.ko defines', name)
for name in ('ffe_learn_skb', 'ffe_receive_skb', 'npu_register_driver'):
    check(name in imports and name.encode() + bytes(1) in kernel, 'missing FFE reference ' + name)
    print('switch.ko imports, kernel contains name', name)
for name in ('spa_set_hashram', 'tm_hash_mode_set', 'zte_api_pp_global_init'):
    check(name in imports and name in hardware, 'missing TM link ' + name)
    print('switch.ko imports, tm.ko defines', name)
