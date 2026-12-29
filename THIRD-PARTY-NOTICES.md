# Third-party notices

Pulse's own code is under the MIT License (see [LICENSE](LICENSE)). The parts below were made by other people
and keep their own licenses.

## In this repository

| Part | Where | License |
|---|---|---|
| jsQR 1.4.0 (reads QR codes), <https://github.com/cozmo/jsQR> | `ui/vendor/` | Apache-2.0, full text in `ui/vendor/jsQR.LICENSE.txt` |
| Screen test photos from budgie-backgrounds 3.0 | `ui/scenes/` | CC0 1.0 (public domain) |
| Changes to Linux kernel drivers for the CF-33 rear camera | `live/config/includes.chroot/usr/src/pulse-camera/` | GPL-2.0, like the Linux kernel. **Not MIT.** |

## In the USB image (pulse.iso)

The image is a Debian 13 system with Pulse on top. Debian's packages are installed unchanged. The main ones:

| Part | Main license |
|---|---|
| Linux kernel | GPL-2.0 |
| Rear camera drivers, built from Debian's kernel source with the changes named above | GPL-2.0 |
| Chromium (shows the dashboard) | BSD-3-Clause, with many parts under other licenses |
| cage, Mesa, X.Org / Xwayland, WirePlumber | MIT and similar |
| PipeWire, ALSA tools, libcamera | MIT, BSD, LGPL and GPL parts |
| Python, FastAPI, Uvicorn, Jinja and other Python packages | Python license, MIT, BSD |
| systemd, util-linux, BlueZ, ModemManager | LGPL and GPL |
| dmidecode, pciutils, usbutils, smartmontools, memtester, stress-ng, nvme-cli, iproute2, ntfs-3g | GPL-2.0 (some "or later") |
| GRUB, live-boot, live-config, dosfstools | GPL-3.0 or later |
| Syslinux | GPL-2.0 or later |
| Fonts: Inter, DejaVu | SIL Open Font License 1.1, Bitstream Vera license |
| Wi-Fi, graphics and sound firmware, Intel and AMD processor updates | Mostly closed source. Each maker's own terms apply |

This is a summary, not the full list. The exact license of every package is in
`/usr/share/doc/<package>/copyright` inside the image, and common license texts are in
`/usr/share/common-licenses/`.

## Source code

- **Debian packages:** <https://sources.debian.org>, and older versions at <https://snapshot.debian.org>.
  To list the exact versions in an image, open the console (Ctrl+Alt+C) and run `dpkg-query -W`.
- **Rear camera drivers:** Debian's `linux` source package, plus `build.sh` and `patch.py` in the folder named above.

Pulse is not made or endorsed by Debian, Google, the Chromium project, Panasonic, Dell or any other company
named here. Their names and trademarks belong to them.
