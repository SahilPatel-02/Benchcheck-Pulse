#!/usr/bin/env python3
"""Boots bootpulse.iso in a QEMU virtual machine and checks that the app comes up.

The VM looks like a laptop with the stick plugged in:
  * the ISO is attached as a USB stick (the way it is used for real),
  * an empty 4 GB NVMe drive stands in for the laptop's own drive (serial BCTEST01),
  * the firmware is either legacy BIOS (SeaBIOS) or UEFI (OVMF), optionally with Secure Boot.

Inside the image, bootpulse-selftest.service (VM only) calls the backend API and prints
"BOOTPULSE-SELFTEST PASS" or "... FAIL <reason>" on the serial port, which we read here.

  python3 ci/vm-boot-test.py dist/bootpulse.iso --firmware uefi-secure --out vm-out

Needs: qemu-system-x86_64, and for UEFI the ovmf package. Uses KVM when /dev/kvm is usable.
"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import time

OVMF = {  # (code, vars) as installed by Debian/Ubuntu's "ovmf" package
    "uefi": ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    # Secure Boot on, with Microsoft's keys enrolled, like a real laptop
    "uefi-secure": ("/usr/share/OVMF/OVMF_CODE_4M.ms.fd", "/usr/share/OVMF/OVMF_VARS_4M.ms.fd"),
}
MARK = "BOOTPULSE-SELFTEST"


def monitor(sock_path, command):
    """Send one command to QEMU's control console ("monitor")."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(sock_path)
            s.recv(4096)  # greeting
            s.sendall((command + "\n").encode())
            time.sleep(0.3)
            s.recv(4096)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("iso")
    ap.add_argument("--firmware", choices=["bios", "uefi", "uefi-secure"], default="uefi")
    ap.add_argument("--out", default="vm-out")
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait for the self-test")
    ap.add_argument("--memory", default="3G")
    a = ap.parse_args()

    out = os.path.abspath(os.path.join(a.out, a.firmware))
    os.makedirs(out, exist_ok=True)
    serial_log = os.path.join(out, "serial.log")
    mon = os.path.join(out, "monitor.sock")
    nvme = os.path.join(out, "internal-drive.img")
    with open(nvme, "wb") as f:
        f.truncate(4 * 1024**3)  # sparse file, takes no real space

    kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
    cmd = [
        "qemu-system-x86_64",
        "-machine", "q35,smm=on" if a.firmware == "uefi-secure" else "q35",
        "-accel", "kvm" if kvm else "tcg", "-cpu", "host" if kvm else "max",
        "-smp", "2", "-m", a.memory,
        "-display", "none", "-vga", "std",
        "-serial", f"file:{serial_log}",
        "-monitor", f"unix:{mon},server,nowait",
        "-nic", "user,model=e1000",
        # the BootPulse stick, on a USB 3 controller; snapshot=on keeps the ISO unchanged
        "-audiodev", "none,id=snd0",
        "-device", "intel-hda", "-device", "hda-duplex,audiodev=snd0",
        "-device", "qemu-xhci,id=xhci",
        "-drive", f"if=none,id=stick,format=raw,snapshot=on,file={os.path.abspath(a.iso)}",
        "-device", "usb-storage,bus=xhci.0,drive=stick,bootindex=0",
        # the laptop's own (empty) drive
        "-drive", f"if=none,id=hd,format=raw,file={nvme}",
        "-device", "nvme,serial=BCTEST01,drive=hd",
    ]
    if a.firmware != "bios":
        code, vars_src = OVMF[a.firmware]
        vars_copy = os.path.join(out, "OVMF_VARS.fd")
        shutil.copy(vars_src, vars_copy)
        if a.firmware == "uefi-secure":
            cmd += ["-global", "driver=cfi.pflash01,property=secure,value=on"]
        cmd += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={code}",
                "-drive", f"if=pflash,format=raw,unit=1,file={vars_copy}"]

    print(f"[{a.firmware}] KVM: {'yes' if kvm else 'no (slow software emulation)'}")
    print(" ".join(cmd), flush=True)
    vm = subprocess.Popen(cmd)
    start = time.time()
    result, line = None, ""
    next_key, next_shot = 5, 30
    try:
        while time.time() - start < a.timeout:
            if vm.poll() is not None:
                result, line = "FAIL", f"QEMU exited with code {vm.returncode}"
                break
            elapsed = time.time() - start
            # Press Enter now and then during the first 90 s, in case the boot menu waits for a key.
            if elapsed >= next_key and elapsed < 90:
                monitor(mon, "sendkey ret")
                next_key += 5
            if elapsed >= next_shot:  # a screenshot every 30 s, to see where a boot got stuck
                monitor(mon, f"screendump {out}/screen-{int(elapsed):04d}s.png -f png")
                next_shot += 30
            try:
                with open(serial_log, errors="replace") as f:
                    for ln in f:
                        if ln.startswith(MARK + " "):
                            line = ln.strip()
                            result = line.split()[1]
            except OSError:
                pass
            if result:
                break
            time.sleep(1)
        else:
            result, line = "FAIL", f"no self-test result within {a.timeout} s (see screenshots)"
        time.sleep(5)  # give the dashboard a moment to draw, then take a final screenshot
        monitor(mon, f"screendump {out}/screen-final.png -f png")
        time.sleep(1)
        if result == "PASS":
            # The keyboard shortcut for the troubleshooting console: press it and see the console open.
            monitor(mon, "sendkey ctrl-alt-f2")
            vt = ""
            for _ in range(75):
                time.sleep(1)
                try:
                    vt = next((ln.strip() for ln in open(serial_log, errors="replace") if ln.startswith("BOOTPULSE-VT ")), "")
                except OSError:
                    pass
                if vt:
                    break
            if vt:
                monitor(mon, f"screendump {out}/screen-console.png -f png")
            print(f"[{a.firmware}] {vt or 'BOOTPULSE-VT FAIL no answer'}")
            if "PASS" not in vt:
                result, line = "FAIL", vt or "Ctrl+Alt+F2 was not tested"
    finally:
        monitor(mon, "quit")
        try:
            vm.wait(timeout=20)
        except subprocess.TimeoutExpired:
            vm.kill()
        os.remove(nvme)

    took = int(time.time() - start)
    print(f"\n----- serial port output ({a.firmware}) -----")
    try:
        print(open(serial_log, errors="replace").read())
    except OSError:
        print("(none)")
    print(f"[{a.firmware}] {line or result}  after {took} s")
    with open(os.path.join(out, "result.txt"), "w") as f:
        f.write(f"{a.firmware}: {line or result} ({took} s)\n")
    sys.exit(0 if result == "PASS" else 1)


if __name__ == "__main__":
    main()
