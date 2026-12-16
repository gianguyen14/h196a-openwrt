"""Program a disposable nandsim, then run genuine OpenWrt twice on a lab board."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from console import exercise, observe_failure
from program import AUDIT, BASE, CHECK, END, SIZE, fixture, parts, program, require, volatile


def summarize(log):
    text = log.read_text(errors='replace').replace('\r', '')

    def found(pattern):
        return bool(re.search(pattern, text, re.M))

    status = re.search(r'^HTTP/1\.[01] (\d+)', text, re.M)
    length = re.search(r'^(\d+) /tmp/testui$', text, re.M)
    return dict(
        cpus_2=found('smp: Brought up 1 node, 2 CPUs') and found('^0-1$'),
        nand=found('128 MiB, block size: 128 KiB, page size: 2048'),
        slot_a=found(r'zte-dualslot: active OpenWrt slot @ 0x700000 '),
        squashfs=found(r'VFS: Mounted root \(squashfs filesystem\)') and
                 found('"rootfs_type": "squashfs"'),
        initial_tmpfs=found('using tmpfs overlay'),
        overlay_jffs2=found(' on /overlay type jffs2 '),
        marker_ok=found('^CHECK_OK$'),
        procd=found('procd: - init -'), ubus=found('"board_name": "zte,zxhn-h196a-v9"'),
        ports=[p for p in ('wan', 'lan1', 'lan2', 'lan3') if found('^ ' + p + '$')],
        http=int(status[1]) if status else None, response_bytes=int(length[1]) if length else 0,
        luci_login=found('^FORM_PRESENT$'),
        errors={key:len(re.findall(pattern, text)) for key, pattern in {
            'panic':'Kernel panic', 'oops':r'Oops:|BUG: ', 'kernel_warning':'WARNING: CPU:',
            'squashfs_error':'SQUASHFS error', 'probe_error':'probe with driver .* failed',
            'oom':'Out of memory:|oom-kill:', 'segfault':'segfault|unhandled page fault',
            'io_error':'I/O error|uncorrectable ECC|jffs2: error'
        }.items()})


def passed(result):
    return (all(result[k] for k in ('cpus_2','nand','slot_a','squashfs','procd','ubus',
                                    'luci_login','overlay_jffs2','marker_ok',
                                    'outside_overlay_unchanged','readback_128_mib'))
            and result['http'] in (200, 403) and result['response_bytes'] > 0
            and len(result['ports']) == 4 and not any(result['errors'].values()))


def negative_control(tmp, qemu, image, readback, revision):
    """Change only an anonymous copy, after the normal 128 MiB comparison."""
    bad = bytearray(readback)
    offset = BASE + (4 << 20)
    require(bad[offset:offset+4] == b'hsqs', 'unexpected rootfs')
    bad[offset] ^= 1
    log = tmp / 'negative.log'
    with volatile(bad) as fd:
        observe_failure(qemu, image, fd, log)
    observed = summarize(log)
    text = log.read_text(errors='replace')
    result = dict(source=revision, control='squashfs_magic_bit0',
                  readback_128_mib=True, nand=observed['nand'],
                  slot_a=observed['slot_a'], squashfs=observed['squashfs'],
                  procd=observed['procd'], panic=observed['errors']['panic'],
                  vfs_error_19='unknown-block(0,0): error -19' in text,
                  root_mount_panic='Kernel panic - not syncing: VFS: Unable to mount root fs' in text)
    print(json.dumps(result, sort_keys=True), flush=True)
    require(result['nand'] and result['root_mount_panic'] and result['vfs_error_19']
            and result['panic'] == 1 and not any(result[k] for k in
            ('slot_a', 'squashfs', 'procd')), 'unexpected negative control')
    return result


def one(tmp, guest, qemu, folder, source, repeat=True, negative=False):
    revision = AUDIT['inspect'](source)['B']['version']
    kernel, root = parts(folder, tmp)
    body = fixture(kernel, root)
    readback = program(tmp, guest, source, body)
    k = readback[BASE:BASE + len(kernel)]
    CHECK['uimage'](k[32:], 0x40008000)
    require(k == kernel and readback[BASE + (4 << 20):][:len(root)] == root,
            'unexpected program result')
    # Direct ARM kernel handoff. Neither Boot ROM nor U-Boot executes.
    image = tmp / 'boot.zImage'
    image.write_bytes(k[96:])
    if negative:
        return negative_control(tmp, qemu, image, readback, revision)
    marker = secrets.token_hex(12)
    results = []
    overlay = BASE + len(body)
    with volatile(readback) as fd:
        for i in range(1 + int(repeat)):
            log = tmp / f'serial-{i}.log'
            try:
                exercise(qemu, image, fd, log, marker, bool(i))
            except RuntimeError:
                print(json.dumps(summarize(log)), flush=True)
                raise
            result = summarize(log)
            require(os.pread(fd, overlay, 0) == readback[:overlay] and
                    os.pread(fd, SIZE - END, END) == readback[END:], 'out-of-overlay change')
            result.update(boot=i+1, source=revision, readback_128_mib=True,
                          outside_overlay_unchanged=True,
                          kernel_sha256=hashlib.sha256(kernel).hexdigest(),
                          root_sha256=hashlib.sha256(root).hexdigest())
            print(json.dumps(result, sort_keys=True), flush=True)
            results.append(result)
    require(all(map(passed, results)), 'review VM result')
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', type=Path, required=True, help='custom QEMU binary')
    parser.add_argument('--guest', type=Path, required=True, help='unpacked Debian armhf packages')
    parser.add_argument('--components', type=Path, required=True, help='trusted CI artifact directory')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--negative-only', action='store_true',
                      help='expect VFS panic on a one-bit fault in a disposable RAM copy')
    mode.add_argument('--once', action='store_true', help='omit second boot and persistence check')
    parser.add_argument('inputs', type=Path, nargs='+', help='private NAND ZIP or BIN')
    args = parser.parse_args()
    os.umask(0o077)
    for path in args.inputs:
        for dump in AUDIT['load'](path):
            with tempfile.TemporaryDirectory() as work:
                one(Path(work), args.guest, args.qemu.resolve(), args.components, dump,
                    repeat=not args.once, negative=args.negative_only)
