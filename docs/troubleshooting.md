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
