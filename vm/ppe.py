"""Transient fw4 test on the emulated board, without network or UCI commit."""
from pathlib import Path
import argparse
import json
import os
import re
import tempfile

from console import exercise
from program import AUDIT, BASE, END, fixture, parts, require, volatile


def probe(send):
    send("lsmod | grep -E '^(nft_flow_offload|nf_flow_table)'", "MODULES")
    for stage, hw in [('SW', 0), ('HW', 1), ('RELOAD', 1), ('BACK', 0)]:
        send(f"uci set firewall.@defaults[0].flow_offloading=1 && uci set firewall.@defaults[0].flow_offloading_hw={hw} && fw4 reload && echo FW4_''OK", stage)
        send("nft list flowtable inet fw4 ft; dmesg | grep 'hardware flow offload'", stage+"LIST")
    send("uci revert firewall && fw4 reload && echo FW4_''OK; nft list table inet fw4 | grep -E 'flowtable|flow add'; dmesg | grep 'hardware flow offload'", "RESTORE")


def run(qemu, folder, source, tmp):
    kernel, root = parts(folder, tmp)
    body = fixture(kernel, root)
    data = source[:BASE] + body.ljust(END - BASE, b'\xff') + source[END:]
    image = tmp / 'kernel.img'
    image.write_bytes(kernel[96:])
    log = tmp / 'serial.log'
    with volatile(data) as fd:
        exercise(qemu, image, fd, log, '0'*24, False, probe)
    return log.read_text(errors='replace').replace('\r', '')


def verify(text):
    text = text.replace('\r', '')
    require(not re.search(r'Kernel panic|WARNING: CPU:|Oops:|BUG: ', text), 'kernel error')
    modules = ('nf_flow_table', 'nf_flow_table_inet', 'nft_flow_offload')
    for name in modules:
        require(re.search('^' + name + r'\s+\d+', text, re.M), 'missing ' + name)
    require(len(re.findall('^FW4_OK$', text, re.M)) == 5, 'fw4 reload failed')
    result = {'modules': modules, 'stages': {}, 'packet_forwarding_tested': False}
    previous = 'MODULES'
    for stage, hw in [('SW', False), ('HW', True), ('RELOAD', True), ('BACK', False)]:
        _, ok, rest = text.partition('\nLAB_' + previous + '\n')
        status, done, rest = rest.partition('\nLAB_' + stage + '\n')
        output, end, _ = rest.partition('\nLAB_' + stage + 'LIST\n')
        require(ok and done and end and '\nFW4_OK\n' in status, 'stage ' + stage)
        ports = re.search(r'devices = \{([^}]+)\}', output)
        expected = ['lan1', 'lan2', 'lan3', 'wan']
        require(ports and sorted(re.findall(r'"(\w+)"', ports[1])) == expected,
                'unexpected flowtable ports')
        flags = bool(re.search(r'^\s*flags offload\s*$', output, re.M))
        events = re.findall(r'ethernet: hardware flow offload (enabled|disabled)', output)
        require(hw == flags and (events[-1:] == ['enabled'] if hw else
                                events[-1:] in ([], ['disabled'])), 'PPE state ' + stage)
        if stage == 'BACK':
            require(events[-1:] == ['disabled'], 'missing unbind')
        result['stages'][stage] = dict(ports=expected, flags_offload=flags, dmesg=events)
        previous = stage + 'LIST'
    restore, done, _ = text.partition('\nLAB_BACKLIST\n')[2].partition('\nLAB_RESTORE\n')
    require(done and '\nFW4_OK\n' in restore and
            not re.search(r'^\s*flowtable |^\s*.*\bflow add @', restore, re.M), 'restore')
    result['restored'] = True
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', type=Path, required=True)
    parser.add_argument('--components', type=Path, required=True)
    parser.add_argument('dump', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    for source in AUDIT['load'](args.dump):
        with tempfile.TemporaryDirectory() as tmp:
            result = verify(run(args.qemu.resolve(), args.components, source, Path(tmp)))
            result['base'] = AUDIT['inspect'](source)['B']['version']
            print(json.dumps(result))
