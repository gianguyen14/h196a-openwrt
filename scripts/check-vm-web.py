"""Summarize captured H196A VM startup tests without publishing raw console logs.

Input is a private directory with one .log for the service diagnostic and one
pid1/*.log for each stock init test. The five dump versions also have private
.trace and .console files from direct QEMU boot. Never ship those inputs.
"""
import argparse
import json
from pathlib import Path
import re


def check(condition, message):
    if not condition:
        raise ValueError(message)


def summarize(path, source):
    text = path.read_text(errors="replace").replace("\r", "")
    check("LAB NAND_MATCH" in text and "LAB NAND_MISMATCH" not in text,
          "NAND readback was not verified")
    check("LAB loopback HTTP OK" in text, "missing HTTP positive control")
    check("LAB guest 6.12.117+deb13-armmp" in text, "different guest kernel")
    check("LAB running httpd" not in text and "LAB process=httpd running" not in text
          and "LAB TCP LISTEN" not in text and "LAB listen_port_hex=" not in text,
          "listener or service observed, re-evaluate manually")
    codes = re.findall(r"LAB wget_rc=(\d+)", text)
    refusals = text.count("127.0.0.1): Connection refused")
    check(len(codes) == refusals and all(int(code) != 0 for code in codes),
          "HTTP results changed, re-evaluate manually")
    missing = "'/proc/zte/verinfo/loadtype': No such file or directory" in text
    result = {"nand_readback_sha256_equal": True, "loopback_control_ok": True,
              "missing_loadtype": missing, "http_get_refused": refusals}
    if source == "pid1":
        check("LAB PID1 complete" in text and "LAB start OEM PID1" in text,
              "incomplete init run")
        samples = re.findall(r"LAB PID1 init sample after (\d+)s", text)
        check(samples == ["3", "9", "18"] and len(codes) == len(samples),
              "missing init samples")
        result["init_pid1_checks"] = len(samples)
    else:
        phases = re.findall(r"LAB phase=(\w+)", text)
        check(phases == ["rc", "norm", "httpd", "final"] and len(codes) == 4
              and "LAB finished" in text, "incomplete service diagnostics")
        status = re.findall(r"LAB httpd exit=(\d+)", text)
        check(len(status) == 1, "missing direct launch exit code")
        result.update(
            config_jffs2_mounted=all(f" /{name} jffs2 " in text
                                    for name in ("usercfg", "defcfg")),
            incompatible_module_count=text.count("invalid module format"),
            plugin_load_message="httpd loading plugins@/lib/httpd/" in text,
            httpd_exit=int(status[0]),
            segfault_reported="Segmentation fault" in text,
        )
    return result


def collect(folder, version):
    row = {"rootfs": version.upper(), "nand": version if version != "c8" else "C10"}
    if version != "c8":
        trace = (folder / (version + ".trace")).read_text(errors="replace")
        check(all(pc in trace[-700:] for pc in ("0xc001086c:", "0xc0010870:", "0xc0010874:")),
              "different final trace, review before reporting")
        row["stock_kernel_console_bytes"] = (folder / (version + ".console")).stat().st_size
        row["stock_kernel_trace_ends_in_uart_loop"] = True
    row["pid1"] = summarize(folder / "pid1" / (version + ".log"), "pid1")
    row["diagnostic"] = summarize(folder / (version + ".log"), "diagnostic")
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps([collect(args.folder, v) for v in ("C3", "C5", "C6", "C10", "C18", "c8")],
                     indent=2))
