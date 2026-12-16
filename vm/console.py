"""OpenWrt-only serial test on a sealed-size anonymous memory file."""
import os
import subprocess
import time

MACHINE = ['-M', 'h196a-lab', '-global', 'cortex-a9-arm-cpu.midr=0x413fc090',
           '-m', '128M', '-smp', '2', '-nodefaults', '-display', 'none',
           '-nic', 'none', '-no-reboot']


def exercise(qemu, image, fd, log, marker, second, probe=None):
    command = [qemu, *MACHINE, '-monitor', 'none', '-serial', 'stdio', '-kernel', image]
    env = dict(os.environ, H196A_LAB_STATE_FD=str(fd))
    env.pop('H196A_LAB_OEM', None)
    env.pop('H196A_LAB_NAND', None)
    with log.open('wb') as output:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=output,
                                 stderr=subprocess.STDOUT, env=env, pass_fds=(fd,))

        def wait(token, seconds=150):
            until = time.monotonic() + seconds
            while time.monotonic() < until and child.poll() is None:
                if token in log.read_bytes().replace(b'\r', b''):
                    return
                time.sleep(.25)
            raise RuntimeError(f'no guest response at {token!r}')

        def send(line, tag):
            # Split the marker so command echo cannot count as a result.
            data = (line + "; printf '\\nLAB_%s\\n' " + tag + "\r").encode()
            for n in range(0, len(data), 6):
                child.stdin.write(data[n:n + 6])
                child.stdin.flush()
                time.sleep(.05)
            wait(b'\nLAB_' + tag.encode() + b'\n')

        try:
            wait(b'Please press Enter')
            wait(b'procd: - init -')
            child.stdin.write(b'\r')
            child.stdin.flush()
            wait(b':~# ')
            send("uname -r; cat /sys/devices/system/cpu/online; cat /proc/mtd", "INFO")
            send("i=0; until pidof uhttpd; do sleep 1; i=$((i+1)); [ $i -lt 90 ] || break; done", "HTTP")
            send("sleep 3; pidof procd; pidof ubusd; pidof uhttpd", "PIDS")
            send("ubus call system board | grep -E 'kernel|model|board_name|rootfs_type'", "BOARD")
            send("ip -o link show | cut -d: -f2", "PORTS")
            send("i=0; until grep -q ' /overlay jffs2 ' /proc/mounts; do sleep 1; i=$((i+1)); [ $i -lt 60 ] || break; done", "OVERLAY")
            send("mount | grep -E 'squashfs|overlay|jffs2'", "MOUNTS")
            if probe is not None:
                probe(send)
                return
            if not marker.isalnum() or len(marker) != 24:
                raise ValueError("invalid marker")
            if not second:
                send(f"echo {marker} > /etc/vm-overlay-check && sync && sleep 3", "SYNC")
            send(f'test "$(cat /etc/vm-overlay-check)" = {marker} && echo CHECK_\'\'OK', "READ")
            send(r'(printf "GET /cgi-bin/luci/ HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n"; sleep 10) | nc 127.0.0.1 80 >/tmp/testui', "GET")
            send("head -1 /tmp/testui; wc -c /tmp/testui", "RESPONSE")
            send("grep -qi luci_username /tmp/testui && grep -qi luci_password /tmp/testui && echo FORM_''PRESENT", "DONE")
        finally:
            child.terminate()
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def observe_failure(qemu, image, fd, log):
    """Capture the isolated failure without supplying any serial input."""
    command = [qemu, *MACHINE, '-monitor', 'none', '-serial', 'stdio', '-kernel', image]
    env = dict(os.environ, H196A_LAB_STATE_FD=str(fd))
    env.pop('H196A_LAB_OEM', None)
    env.pop('H196A_LAB_NAND', None)
    with log.open('wb') as output:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                                 stderr=subprocess.STDOUT, env=env, pass_fds=(fd,))
        try:
            until = time.monotonic() + 60
            while time.monotonic() < until and child.poll() is None:
                if b'Kernel panic' in log.read_bytes():
                    break
                time.sleep(.25)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
