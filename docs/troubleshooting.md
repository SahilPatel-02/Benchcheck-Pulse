# Troubleshooting layer

Technicians only need the dashboard. This layer sits on top of it for whoever solves problems.

| Open it with | What you get |
|---|---|
| **Ctrl+Alt+T**, or tap the Pulse logo five times | **Troubleshoot** screen: problems first, each with what to do |
| **Ctrl+Alt+C** (or Ctrl+Alt+F2, on some laptops Ctrl+Alt+Fn+F2) | **Console**: a text screen for typing commands. No login. Press Ctrl+Alt+C again, or type `back`, to return. Works even if the dashboard is frozen |

The shortcuts do not work while the keyboard test is open, because that test captures every key.

**Troubleshoot screen buttons:** *Technical details* shows the raw messages, *Save support log* writes everything
to the `LOGS` folder on the PULSEREPORT drive, *Restart dashboard* reloads the screen (unsaved results are lost).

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
| Ethernet | Only real network sockets. Modems and Wi-Fi are left out. "Cable link" needs both a carrier and a speed from the network chip, which is named next to it. |
| GPS | Data sent by the GPS chip or the modem, with its checksum verified. Never from Wi-Fi. |
| Battery | The battery's own chip. "Not reported" means that this battery does not tell. |
| Rear camera on some tablets | A sensor wired to the Intel imaging chip. For the CF-33 mk1, **Try the rear camera** in the Camera test loads drivers that Pulse builds itself (`/usr/src/pulse-camera`). It is experimental, Secure Boot must be off, and nothing loads until the button is pressed. On other models use the Windows Camera app. **Save camera details** writes the wiring (BIOS tables, chip names, kernel messages) to `LOGS/camera_….zip` on the pen drive. |
