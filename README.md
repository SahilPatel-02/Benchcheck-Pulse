# Pulse

*Hardware diagnostics that boot from a USB stick. Made by Sahil Patel.*

A bootable USB stick for testing and grading refurbished rugged laptops and tablets
(Panasonic Toughbook / Toughpad, Dell Rugged, and any other x86 laptop) **without
installing Windows**. Plug it in, pick it in the boot menu, and a touch-friendly
dashboard appears. Nothing is installed on the unit and its drive is never written to.

What it checks:

| Automatic | Interactive (tech confirms Pass / Fail) |
|---|---|
| Model, serial, BIOS, CPU, RAM, GPU | Every keyboard key, Fn keys, keyboard backlight |
| Battery health % per pack, cycles, charging | Trackpad: move, clicks, two-finger scroll |
| SSD/HDD SMART health, hours, wear | Touchscreen dead zones, multi-touch, pen pressure |
| Which input devices are fitted vs. expected | Screen colours, dead pixels, **burn-in** (grey screens), brightness |
| RAM test (memtester on ~90% of free RAM, all cores) | Cameras, speakers left/right with volume, microphone with live level and playback |
| **Company locks**: signs of MDM / Intune, Autopilot, Entra or domain join, Absolute (a hint, not proof) | Windows setup result: locked, or clean |
| CPU stress test: temperature, clock speed, fan, throttling | Every USB port (with speed), Ethernet link, video out |
| Drive self-test and read-only surface scan (bad / slow sectors) | Wi-Fi, Bluetooth, LTE modem/SIM, GPS |
| **QR labels** for every part (unit, battery, RAM, drives, detachable keyboard…): `P/N:…-S/N:…`; scan them later to fill the numbers in | Screen: seven colours, four pictures, and moving colours that clear temporary burn |
| | Grade: overall / screen / case, defect checklist, notes |

Saving a report is optional. It is saved as an HTML file named
`Model_Serial_date.html` in the `REPORTS` folder on the stick's **PULSEREPORT** drive,
which you can open on any Windows PC.

---

**Grades:** the report uses three grades, from worst to best: **True**, **Shopify**, **Amazon**
(overall, screen and case), plus "Parts only" for the overall grade.

**Keyboard test:** a full keyboard including the number pad, Pause, Scroll Lock, both Win keys and the
media/Fn keys. The number pad, media keys and the extra "< >" key are optional unless you switch them on in the test.

**Lost on a blocked page?** New tabs open the dashboard. If a browser error page ever shows,
press **Alt+Left** (back) or **Ctrl+W** (close the tab); **Ctrl+Tab** switches tabs.

## 1. Build the image (once, on your own PC)

You need Linux to build it. On Windows the easiest way is WSL:

1. Open **PowerShell as Administrator** and run:
   ```
   wsl --install -d Debian
   ```
   Reboot when asked. After the reboot, a Debian window opens: choose a username and password.
2. In the Debian window, go to the project and build it:
   ```
   cd /mnt/c/Users/<you>/pulse   # the folder where you saved this project
   sudo ./build.sh
   ```
   The first build takes about 20–40 minutes because it downloads packages. Later builds are faster.
   The result is `dist\pulse.iso` inside that folder (about 1.5 GB).

**No WSL?** Put the project on GitHub, open **Actions → build-image → Run workflow**,
and download `pulse-iso` from the finished run.

## 2. Write it to a USB stick

Use a stick of 4 GB or more. **Everything on the stick is erased.**

- **balenaEtcher** (simplest): *Flash from file* → `pulse.iso` → pick the stick → *Flash*.
- **Rufus**: pick the ISO, click *Start*, and when asked choose **"Write in DD Image mode"**.
  ISO mode drops the reports partition.

After that, the stick works on any work computer. No software is needed on them.

## 3. Test a unit

1. Plug in the stick and power on while pressing the boot-menu key:
   - Panasonic: **F2** opens the BIOS setup (Boot tab, or "Boot Override"). On many models **F12** or
     **Esc** gives a one-time boot menu.
   - Dell: **F12**.
   - Tablets with no keyboard: open the BIOS setup with the on-screen/hardware button combination and pick the USB device.
2. Choose the USB entry (UEFI or legacy, either works). The dashboard opens in about 30–60 seconds.
3. Tap tiles to run tests. Tile colours: green = pass, red = fail, amber = check, grey = not tested, faded = not fitted.
4. Docked a keyboard (CF-33, CF-20) or plugged something in? Tap **Rescan**.
5. **Grade & Save** → choose the grades and defects → **Save report** (optional).
6. **Shut down** when finished, then remove the stick.

Tips:
- In the keyboard test the keys are captured. Close it with **Close**, or press **Esc three times** quickly.
- In the touch test use **Move bar** to reach the cells under the toolbar.
- Burn marks show best on the screen test's grey steps. "Clear a burn mark" then tells temporary from permanent burn.

### Troubleshooting

| Problem | Fix |
|---|---|
| Unit will not boot the stick | In the BIOS, disable **Secure Boot**, or enable **USB boot / Legacy (CSM)** on older CF-31/CF-53. |
| Black screen or stuck after boot | Reboot and choose **"safe graphics mode"** in the stick's boot menu. The app also switches to software graphics by itself after two failed starts. |
| Wi-Fi "hard blocked" | Turn on the unit's wireless switch, or check the BIOS wireless settings. |
| LTE modem not found | Wait 30 s after boot and test again. Some modules are disabled in the BIOS. |
| Report says "temporary memory" | The stick was written in Rufus ISO mode. Re-flash it in DD mode, or plug in a second USB stick and save again. |
| Something is wrong | **Ctrl+Alt+T** opens Troubleshoot, **Ctrl+Alt+C** opens the console. See [docs/troubleshooting.md](docs/troubleshooting.md). |
| Storage shows no drive | The BIOS probably has the drive controller in **RAID / Intel RST** mode: set it to **AHCI**. If the BIOS itself warned about the drive (SMART), the drive is failing. |

---

## Adding or adjusting a model

Models are simple text files in `profiles/`. To add one, copy a similar file and edit it:

```yaml
name: Panasonic Toughbook CF-33 (12" detachable)
match: ['CF-?33']          # matched against the BIOS model string (shown in the System tile)
form_factor: detachable
expect:
  keyboard: detachable     # yes | detachable | optional | no | auto
  touchscreen: yes         # "yes" turns the tile red when the device is missing
  pen: optional
  batteries_min: 1
checklist_extra:           # extra items on the grading checklist
  - Keyboard dock latch OK
notes: "Shown as a yellow banner at the top of the dashboard."
```

A unit with no matching file uses `generic.yaml` and gets a tile for everything detected.
After editing, rebuild the image (step 1).

Keyboard layouts are in `ui/layouts/` (`laptop-us.json`). Keys not in the layout still show
under "Other keys", so a model-specific layout is optional.

> The model profiles were written from general model knowledge. Check each
> profile's `expect` values the first time you test that model, especially the FZ-56.

## For developers

```
backend/        Python FastAPI service (runs as root on the unit, port 8080)
  probes/       one module per hardware area (battery, storage, input_events, radios, …)
  profiles.py   DMI → profile matching
  report.py     HTML/JSON report writer
ui/             dashboard (plain HTML/JS, no build step), tests.js = interactive tests
profiles/       model YAML files
live/           Debian live-build config (packages, kiosk autostart, systemd units)
build.sh        builds dist/pulse.iso + PULSEREPORT partition
tests/          pytest unit tests and API tests (run on any OS, no hardware needed)
ci/             vm-boot-test.py: boots the ISO in QEMU and checks the app comes up
```

Run the tests: `python -m pip install pytest pyyaml jinja2 fastapi httpx && python -m pytest tests`
(`tests/test_api.py` calls the HTTP API against a pretend CF-33 built from fake `/sys` files.)

Every pull request runs the **build-image** workflow on GitHub: unit tests, the ISO build, then a
boot test of the ISO as a USB stick in a virtual machine with legacy BIOS, UEFI, and UEFI with
Secure Boot. Inside the VM only, `pulse-selftest.service` calls the API and prints
`PULSE-SELFTEST PASS` on the serial port. Each run keeps the ISO and VM screenshots under
*Artifacts*. To boot-test an ISO yourself on Linux: `sudo apt install qemu-system-x86 ovmf` then
`python3 ci/vm-boot-test.py dist/pulse.iso --firmware uefi`.

Preview the UI on any PC with a pretend laptop: `python dev/demo_server.py`, then open
http://127.0.0.1:8090. More ways to test without GitHub Actions: [docs/local-testing.md](docs/local-testing.md).

## License

Pulse is free to use, change and share under the [MIT License](LICENSE). Open-source parts made by others keep
their own licenses: see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
