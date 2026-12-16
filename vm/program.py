"""Linux ARM virtual NAND programmer. Input dumps and snapshots remain private."""
import contextlib
import fcntl
import hashlib
import lzma
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess as sp
import tempfile
import time
import zlib

HERE = Path(__file__).resolve().parent
CHECK = runpy.run_path(str(HERE.parent / 'scripts/check-full.py'))
AUDIT = runpy.run_path(str(HERE.parent / 'scripts/audit-nand.py'))
BLOCK, SIZE, BASE, END = 131072, 128 << 20, 7 << 20, 32 << 20


def require(condition, why):
    if not condition:
        raise RuntimeError(why)


def parts(folder, tmp):
    checks = (folder / 'SHA256SUMS').read_text().splitlines()
    expected = ['README.txt', 'parts.txt', 'kernel.qcow2', 'root.qcow2']
    require(len(checks) == 4, 'manifest size')
    for line, name in zip(checks, expected):
        require(line == hashlib.sha256((folder / name).read_bytes()).hexdigest()
                + '  ' + name, 'disk transport hash')
    records = (folder / 'parts.txt').read_text().splitlines()
    require(len(records) == 2, 'parts count')
    result = []
    for item, name, limit in zip(records, ('kernel', 'root'), (4 << 20, 157 * BLOCK)):
        label, length, digest = item.split()
        n = int(length)
        require(label == name and 0 < n <= limit, 'part size')
        path = tmp / name
        sp.run(['qemu-img', 'convert', '-f', 'qcow2', '-O', 'raw',
                folder / (name + '.qcow2'), path], check=True, timeout=30)
        raw = path.read_bytes()
        require(len(raw) == (n + 511) // 512 * 512 and not any(raw[n:]), 'sector padding')
        require(hashlib.sha256(raw[:n]).hexdigest() == digest, 'part hash')
        result.append(raw[:n])
    kernel, root = result
    require(kernel[:32] == AUDIT['MARKER'] and root[:4] == b'hsqs', 'part signatures')
    dtb = tmp / 'board.dtb'
    dtb.write_bytes(CHECK['uimage'](kernel[32:], 0x40008000))
    CHECK['board'](dtb, False)
    return kernel, root


def fixture(kernel, root):
    """Test only Linux partition discovery. Deliberately omit OEM model,
    container, signatures and boot checks. Never distribute this as firmware."""
    require(0 < len(kernel) <= 4 << 20 and 0 < len(root) <= 157 * BLOCK, 'extents')
    k = kernel.ljust(4 << 20, b'\0')
    r = root.ljust((len(root) + BLOCK - 1) // BLOCK * BLOCK, b'\xff')
    h = bytearray(512)
    h[16:32] = b'VM-ONLY-NO-FLASH'
    struct.pack_into('<I', h, 0x34, len(k) - 32)
    struct.pack_into('<I', h, 0x40, len(r))
    struct.pack_into('<I', h, 0xa4, zlib.crc32(h[:0xa4]))
    h[0xf4:0x104] = AUDIT['MAGIC']
    return k + r + bytes(h).ljust(BLOCK, b'\xff')


def make_initrd(tmp, guest, body):
    tree = tmp / 'tree'
    lab = tree / 'lab'
    for name in ['lab/bin', 'dev', 'sys', 'proc']:
        (tree / name).mkdir(parents=True)
    shutil.copyfile(HERE / 'init', tree / 'init')
    (tree / 'init').chmod(0o755)
    for name in ['bin/busybox', 'sbin/flash_erase', 'lib/arm-linux-gnueabihf/libc.so.6',
                 'lib/arm-linux-gnueabihf/ld-linux-armhf.so.3']:
        shutil.copy(guest / 'usr' / name, lab)
    for name in ['virtio_blk', 'virtio_mmio', 'nandsim']:
        source, = (guest / 'usr/lib/modules').rglob(name + '.ko.xz')
        (lab / (name + '.ko')).write_bytes(lzma.decompress(source.read_bytes()))
    (lab / 'slot').write_bytes(body)
    initrd = tmp / 'lab.cpio'
    names = ''.join(str(p.relative_to(tree)) + '\n' for p in sorted(tree.rglob('*')))
    with initrd.open('wb') as dst:
        sp.run(['cpio', '--quiet', '-o', '-H', 'newc', '-R', '0:0'], input=names.encode(),
               stdout=dst, cwd=tree, check=True)
    return initrd


def program(tmp, guest, source, body):
    require(len(source) == SIZE and len(body) % BLOCK == 0 and
            0 < len(body) <= END - BASE - 2 * BLOCK, 'geometry')
    vmlinuz, = (guest / 'boot').glob('vmlinuz-*-armmp')
    cmd = ['qemu-system-arm', '-M', 'virt', '-cpu', 'cortex-a15', '-m', '512M',
           '-display', 'none', '-nic', 'none', '-serial', 'stdio', '-monitor', 'none',
           '-nodefaults', '-no-reboot', '-kernel', vmlinuz,
           '-initrd', make_initrd(tmp, guest, body), '-append',
           'console=ttyAMA0 loglevel=4 rdinit=/init panic=1']
    log = tmp / 'flash.log'
    with tempfile.TemporaryFile(dir=tmp) as src, tempfile.TemporaryFile(dir=tmp) as dst:
        src.write(source)
        src.flush()
        dst.truncate(SIZE)
        for disk, name, ro in [(src, 'LAB_SOURCE', 'on'), (dst, 'LAB_VOLATILE', 'off')]:
            cmd += ['-drive', f'file=/proc/self/fd/{disk.fileno()},if=none,format=raw,id={name},readonly={ro}',
                    '-device', f'virtio-blk-device,drive={name},serial={name}']
        with log.open('wb') as out:
            vm = sp.Popen(cmd, stdin=sp.PIPE, stdout=out, stderr=sp.STDOUT,
                          pass_fds=(src.fileno(), dst.fileno()))
            try:
                for _ in range(450):
                    if b'LAB_READY' in log.read_bytes() or vm.poll() is not None:
                        break
                    time.sleep(.2)
                require(b'LAB_READY' in log.read_bytes(), 'NAND initialization failed')
                dst.seek(0)
                require(dst.read() == source, 'pre-write mismatch')
                vm.communicate(input=b'MATCH\n', timeout=90)
                require(vm.returncode == 0 and b'LAB_READBACK' in log.read_bytes(),
                        'programming failed')
            finally:
                if vm.poll() is None:
                    vm.kill()
                    vm.wait()
        dst.seek(0)
        data = dst.read()
    require(data[:BASE] == source[:BASE] and data[END:] == source[END:], 'outside slot changed')
    require(data[BASE:END] == body.ljust(END - BASE, b'\xff'), 'NAND readback mismatch')
    return data


@contextlib.contextmanager
def volatile(data):
    require(len(data) == SIZE, 'NAND size')
    fd = os.memfd_create('h196a-lab', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        with os.fdopen(os.dup(fd), 'wb') as f:
            f.write(data)
            f.write(b'\xff' * (SIZE // 2048 * 64))
        # Linux F_ADD_SEALS, SEAL_SEAL | SEAL_GROW | SEAL_SHRINK.
        fcntl.fcntl(fd, getattr(fcntl, 'F_ADD_SEALS', 1033), 0x01 | 0x04 | 0x02)
        yield fd
    finally:
        os.close(fd)
