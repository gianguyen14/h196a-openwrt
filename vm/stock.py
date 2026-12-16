"""Boot audited OEM bank B with no networking or console input."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import struct
import subprocess
import tempfile
import time
import zlib

from console import MACHINE
from program import AUDIT, BLOCK, HERE, SIZE, require


def handoff(dump):
    # Reconstruct only observed fields of the bootloader's in-RAM descriptor.
    result = AUDIT['inspect'](dump)
    b = bytearray(0x554)
    struct.pack_into('<4I', b, 0, 0xcccccccc, 0x55555555, 0xaaaaaaaa, 0x11111111)
    struct.pack_into('<4I', b, 0x30, 3, 2, 2, 1)  # normal boot, select B
    for i, key in enumerate('AB'):
        slot = result[key]
        base = AUDIT['BASES'][i]
        h = int(slot['header'], 16)
        r = int(slot['root_offset'], 16)
        p = 0x128 + 0x21c * i
        b[p:p+512] = dump[h:h+512]
        struct.pack_into('<I', b, p - 4, r + slot['root_length'])
        struct.pack_into('<II', b, p + 8, base + 32, r)
        struct.pack_into('<I', b, 0x54 + 24 * i, base)
    struct.pack_into('<I', b, 0xa0, sum(b))
    require(result['B']['root_contiguous_crc'], 'bank B CRC')
    u = AUDIT['BASES'][1] + 32
    size = struct.unpack_from('>I', dump, u + 12)[0]
    return b, dump[u + 64:u + 64 + size], result['B']


def c8_view(base, update):
    """Hybrid boot test only. Preserve original C8 kernel and encrypted filesystem."""
    stock = runpy.run_path(str(HERE.parent / 'scripts/extract-stock-evidence.py'))
    data = update.read_bytes()
    require(hashlib.sha256(data).hexdigest() == stock['REFERENCE_SHA256'], 'unrecognized C8')
    h = 20 + struct.unpack_from('<I', data, 16)[0]
    header = data[h:h+512]
    nk, k, ck, nr, r, cr = struct.unpack_from('<6I', header, 0x34)
    kernel, root = data[k:k+nk], data[r:r+nr]
    require(zlib.crc32(kernel) == ck and zlib.crc32(root) == cr, 'C8 CRC')
    view = bytearray(base)
    pos = AUDIT['BASES'][1]
    slot = AUDIT['SLOT']
    view[pos:pos+slot] = b'\xff' * slot
    view[pos:pos+32] = AUDIT['MARKER']
    view[pos+32:pos+32+nk] = kernel
    start = pos + (32 + nk + BLOCK-1) // BLOCK * BLOCK
    view[start:start+nr] = root
    view[start+nr:start+nr+512] = header
    return bytes(view)


def services(memory):
    """Read allowlisted task names from a stopped lab VM. Check both list
    directions and kernel/user anchors. A missing list is inconclusive."""
    def link(i):
        if not 0 <= i <= len(memory) - 4:
            return -1
        return struct.unpack_from('<I', memory, i)[0] - 0xc0000000

    label = memory.find(b'swapper/0\0', 0x400000, 0x800000)
    if label < 0:
        return None
    for distance in range(4, 1536, 4):
        current = head = label - distance
        names = set()
        for _ in range(512):
            other = link(current)
            if other < 0 or link(other+4) != current or other+distance+16 > len(memory):
                break
            current = other
            at = current + distance
            names.add(memory[at:at+16].split(b'\0')[0])
            if current == head:
                if {b'init', b'kthreadd', b'swapper/0'} <= names:
                    return {n:n.encode() in names for n in
                            ('init', 'rc', 'insmod', 'getty', 'cspd', 'httpd')}
                break
    return None


def observe(qemu, dump, hybrid=False, checkpoints=(45,85)):
    descriptor, kernel, bank = handoff(dump)
    version = bank['version']
    with tempfile.TemporaryDirectory(prefix='zte-') as tmp:
        folder = Path(tmp)
        (folder / 'board').write_bytes(descriptor)
        (folder / 'kernel').write_bytes(kernel)
        (folder / 'nand').write_bytes(dump)
        env = dict(os.environ, H196A_LAB_OEM='board', H196A_LAB_NAND='nand')
        env.pop('H196A_LAB_STATE_FD', None)
        command = [qemu, *MACHINE, '-serial', 'null', '-monitor', 'stdio', '-kernel', 'kernel']
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 cwd=folder, env=env)
        start = time.monotonic()
        try:
            for seconds in checkpoints:
                time.sleep(max(0, start+seconds-time.monotonic()))
                if child.poll() is not None:
                    raise RuntimeError('OEM VM exited before sample')
                child.stdin.write(b'stop\npmemsave 0x40000000 0x8000000 snap\ncont\n')
                child.stdin.flush()
                path = folder / 'snap'
                for _ in range(200):
                    if path.exists() and path.stat().st_size == SIZE:
                        break
                    time.sleep(.1)
                memory = path.read_bytes()
                path.unlink()
                require(len(memory) == SIZE, 'incomplete snapshot')
                print(json.dumps(dict(version=version, host_seconds=seconds,
                                      hybrid=hybrid, processes=services(memory))), flush=True)
                del memory
        finally:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', type=Path, required=True)
    parser.add_argument('--c8', type=Path, help='original vendor package for hybrid boot')
    parser.add_argument('inputs', type=Path, nargs='+')
    args = parser.parse_args()
    os.umask(0o077)
    for archive in args.inputs:
        for data in AUDIT['load'](archive):
            observe(args.qemu.resolve(), c8_view(data, args.c8) if args.c8 else data,
                    bool(args.c8))
