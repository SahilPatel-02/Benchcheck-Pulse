#!/usr/bin/env python3
"""Boots pulse.iso in a QEMU virtual machine and checks that the app comes up.

The VM looks like a laptop with the stick plugged in:
  * the ISO is attached as a USB stick (the way it is used for real),
  * an empty 4 GB NVMe drive stands in for the laptop's own drive (serial BCTEST01),
  * the firmware is either legacy BIOS (SeaBIOS) or UEFI (OVMF), optionally with Secure Boot.

Inside the image, pulse-selftest.service (VM only) calls the backend API and prints
"PULSE-SELFTEST PASS" or "... FAIL <reason>" on the serial port, which we read here.

  python3 ci/vm-boot-test.py dist/pulse.iso --firmware uefi-secure --out vm-out

Needs: qemu-system-x86_64, and for UEFI the ovmf package. Uses KVM when /dev/kvm is usable.
"""
import argparse
import base64
import collections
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
MARK = "PULSE-SELFTEST"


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
    except OSError as e:
        print(f"monitor: '{command}' not sent: {e}", flush=True)


def dashboard_visible(sock_path, out):
    """True if the dashboard's dark background really is on the screen (not a black or text screen)."""
    ppm = os.path.join(out, "check.ppm")
    monitor(sock_path, f"screendump {ppm}")
    time.sleep(1)
    try:
        with open(ppm, "rb") as f:
            data = f.read()
        os.remove(ppm)
    except OSError:
        return False
    pixels = data.split(b"\n", 3)[3]  # after "P6", the size and "255"
    want = (0x0c, 0x0f, 0x13)  # --bg in ui/style.css
    sample = [pixels[i:i + 3] for i in range(0, len(pixels) - 2, 3 * 101)]
    size, common = data.split(b"\n", 3)[1].decode(), collections.Counter(p.hex() for p in sample).most_common(6)
    print(f"screen {size}, most common colours {common}", flush=True)
    near = sum(all(abs(a - b) <= 5 for a, b in zip(p, want)) and any(p) for p in sample)
    print(f"dashboard background covers {100 * near // max(1, len(sample))}% of the screen", flush=True)
    return near > len(sample) * 0.15


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("iso")
    ap.add_argument("--firmware", choices=["bios", "uefi", "uefi-secure"], default="uefi")
    ap.add_argument("--out", default="vm-out")
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait for the self-test")
    ap.add_argument("--memory", default="3G")
    ap.add_argument("--safe", action="store_true", help="boot the second menu entry (safe graphics mode)")
    a = ap.parse_args()

    out = os.path.abspath(os.path.join(a.out, a.firmware + ("-safe" if a.safe else "")))
    os.makedirs(out, exist_ok=True)
    serial_log = os.path.join(out, "serial.log")
    mon = os.path.join(out, "monitor.sock")
    nvme = os.path.join(out, "internal-drive.img")
    with open(nvme, "wb") as f:
        f.truncate(4 * 1024**3)  # sparse file, takes no real space

    kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
    # Safe mode on UEFI draws on the picture set up by the firmware, as on a real laptop. With "std", GRUB
    # uses its own Bochs driver behind the firmware's back and the picture is scrambled; no real unit has
    # that card, so use one that GRUB leaves to the firmware.
    graphics = ["-vga", "none", "-device", "virtio-vga"] if a.safe and a.firmware != "bios" else ["-vga", "std"]
    cmd = [
        "qemu-system-x86_64",
        "-machine", "q35,smm=on" if a.firmware == "uefi-secure" else "q35",
        "-accel", "kvm" if kvm else "tcg", "-cpu", "host" if kvm else "max",
        "-smp", "2", "-m", a.memory,
        "-display", "none", *graphics,
        "-serial", f"file:{serial_log}",
        "-monitor", f"unix:{mon},server,nowait",
        "-nic", "user,model=e1000",
        # the Pulse stick, on a USB 3 controller; snapshot=on keeps the ISO unchanged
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
                if a.safe:  # Home = first entry, Down = the one below it
                    monitor(mon, "sendkey home")
                    monitor(mon, "sendkey down")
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
        if result == "PASS" and a.safe and "PULSE-MODE safe" not in open(serial_log, errors="replace").read():
            result, line = "FAIL", "the normal entry was booted instead of safe graphics mode"
        if result == "PASS" and not dashboard_visible(mon, out):
            result, line = "FAIL", "the dashboard runs but is not visible on the screen"
            with open(f"{out}/screen-final.png", "rb") as f:  # readable from the log: base64 -d
                print("screenshot:", base64.b64encode(f.read()).decode(), flush=True)
        if result == "PASS":
            # The console shortcuts: the VM says which one it waits for, we press it.
            vt, end = "", time.time() + 180
            keys = {"PULSE-VT READY F2": "ctrl-alt-f2", "PULSE-VT READY C": "ctrl-alt-c"}
            while time.time() < end and not vt:
                time.sleep(2)
                with open(serial_log, errors="replace") as f:
                    lines = [ln.strip() for ln in f if ln.startswith("PULSE-VT ")]
                vt = next((ln for ln in lines if ln.startswith(("PULSE-VT PASS", "PULSE-VT FAIL"))), "")
                if lines and not vt and keys.get(lines[-1]):
                    monitor(mon, "sendkey " + keys.pop(lines[-1]))
                    time.sleep(2)
                    monitor(mon, f"screendump {out}/screen-console.png -f png")
            print(f"[{a.firmware}] {vt or 'PULSE-VT FAIL no answer'}")
            if "PASS" not in vt:
                result, line = "FAIL", vt or "the console shortcuts were not tested"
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
