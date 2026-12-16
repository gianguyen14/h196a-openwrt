"""Prepare an unpacked QEMU 10.0.13+ds source tree for the isolated lab."""
from pathlib import Path
import shutil
import sys

here = Path(__file__).resolve().parent
src = Path(sys.argv[1])
if (src / 'VERSION').read_text().strip() != '10.0.13':
    raise SystemExit('Use the pinned QEMU source')


def edit(name, a, b):
    path = src / name
    s = path.read_text()
    if b in s:
        return
    if s.count(a) != 1:
        raise SystemExit('Unexpected QEMU source in ' + name)
    path.write_text(s.replace(a, b))


edit('pc-bios/meson.build', 'if unpack_edk2_blobs\n',
     "if unpack_edk2_blobs and get_option('install_blobs')\n")
edit('hw/arm/boot.c', 'WRITE_WORD(p, 0x414f4d50);',
     'WRITE_WORD(p, getenv("H196A_LAB_OEM") ? 0x54410011 : 0x414f4d50);')
for name, line in [('configs/devices/arm-softmmu/default.mak', 'CONFIG_VEXPRESS=y'),
                   ('hw/arm/vexpress.c', '#include "h196a-lab.inc"')]:
    path = src / name
    if line not in path.read_text().splitlines():
        with path.open('a') as stream:
            stream.write('\n' + line + '\n')
for name in ('h196a-lab.inc', 'qspi.inc'):
    shutil.copyfile(here / name, src / 'hw/arm' / name)
