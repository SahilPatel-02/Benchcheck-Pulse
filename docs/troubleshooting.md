# Troubleshooting layer

Technicians only need the dashboard. This layer sits on top of it for whoever solves problems.

| Open it with | What you get |
|---|---|
| **Ctrl+Alt+T**, or tap the Pulse logo five times | **Troubleshoot** screen: problems first, each with what to do |
| **Ctrl+Alt+C** (or Ctrl+Alt+F2, on some laptops Ctrl+Alt+Fn+F2) | **Console**: a text screen for typing commands. No login. Press Ctrl+Alt+C again, or type `back`, to return. Works even if the dashboard is frozen |

The shortcuts do not work while the keyboard test is open, because that test captures every key.

**Troubleshoot screen buttons:** *Technical details* shows the drives, the hardware errors and Pulse's own messages, each with a line on what it is for, *Save support log* writes everything
to the unit's folder on the PULSEREPORT drive, *Restart dashboard* reloads the screen (unsaved results are lost).

**Console commands:** `check`, `drives`, `logs`, `fix-screen`, `fix-sound`, `save-log`, `help-pulse`, `back`.

## Boot menu

- **Pulse by Sahil Patel**: the normal start.
- **Pulse - safe graphics mode**: skips the graphics driver and draws on the basic display the BIOS sets up (Xorg instead of cage). Slower. Use it only when the normal start stays black.
  Everything works, but drawing is slower and screen brightness may not be adjustable.
- "EFI stub: UEFI Secure Boot is enabled" is information, not an error.

## Common problems

| What you see | What to do |
|---|---|
| Storage: "Hidden by a BIOS setting" | BIOS (F2 on Dell), storage operation: change RAID On to AHCI/NVMe. An installed Windows may stop booting. |
| Storage: "No drive found" | Reseat the drive, try a known-good one. |
| No sound | Troubleshoot, then Restart next to *Sound system*. |
| Black screen after the boot menu | Restart and choose safe graphics mode. |

## What the readings are based on

| Reading | Where it comes from |
|---|---|
| Locks & MDM | The registry of the Windows on the drive and of each user in it (opened read-only), plus what the BIOS says about passwords and Absolute. A school or work account that someone only signed in with is reported as an account, not as a lock. Red means the drive holds a company's Autopilot registration. Microsoft keeps the Autopilot list itself, so only Windows setup with internet proves that a unit is free. A BitLocker or wiped drive cannot be read. |
| USB ports | The BIOS lists USB ports, but often too many: each USB-C socket also appears as normal USB ports. Pulse takes those off the number, and learns which belong together when a USB-C plug and its device appear at the same moment. The number of normal USB ports can be corrected in the Ports test. It is kept per model in `SETTINGS/port-settings.json` on the pen drive. The BIOS can also leave real sockets out, for example when they are wired through a hub inside the unit (Toughbook CF-54). Anything plugged in while Pulse runs counts, wherever it is. A device that was there from the start in a place that may be internal must be taken out and put back first. |
| Headphone jack | The sensor in the sound chip. It only counts after the sensor went from "out" to "in", because some chips say "in" at start-up. |
| Ethernet | Only real network sockets. Modems and Wi-Fi are left out. A network chip that Linux cannot start is listed and must be tested in Windows. "Cable link" needs both a carrier and a speed from the network chip, which is named next to it. |
| GPS | Data sent by the GPS chip or the modem, with its checksum verified. Never from Wi-Fi. |
| Battery | The battery's own chip. "Not reported" means that this battery does not tell. Watts are what goes into or comes out of the battery, so they are lower than the charger's rating: the laptop itself uses the rest. |
| Charger strength | Only USB-C chargers announce it. For a round or slim plug, read the label. |
| Charging test | One minute of readings. A charge limit (Lenovo conservation mode, or a start/stop level) is lifted during the test and then put back. If the unit loses power during the test, check that setting in Windows. |
| Screen | The data block in the panel (EDID): maker, model, size, year and the fastest refresh rate. IPS, TN or OLED is read from the panel's model number and left out when the number does not tell. |
| Rear camera on some tablets | A sensor wired to the Intel imaging chip. For the CF-33 mk1, **Try the rear camera** in the Camera test loads drivers that Pulse builds itself (`/usr/src/pulse-camera`). It is experimental, Secure Boot must be off, and nothing loads until the button is pressed. On other models use the Windows Camera app. **Save camera details** writes the wiring (BIOS tables, chip names, kernel messages) to `camera_….zip` in the unit's folder on the pen drive. |

## Saved files

Everything on the PULSEREPORT drive is in `REPORTS`, one folder per unit: `REPORTS/<model>_<serial>/` holds its reports,
labels, support logs and camera files. **`FIND-A-UNIT.html`** lists all units with a search box, `units.csv` is the same list
for Excel. Both are updated each time a report is saved. Copy the whole `REPORTS` folder so that the links keep working.
