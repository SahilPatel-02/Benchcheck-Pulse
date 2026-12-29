# Rear camera drivers for the Panasonic CF-33 (first version)

The CF-33's rear camera is an OV8858 sensor on Intel's IPU3 imaging chip, powered by a TPS68470 power
chip. Debian's kernel has the imaging chip driver, but not the sensor and power chip drivers, and Linux does not
know how the CF-33 is wired. `build.sh` builds the missing drivers from Debian's own kernel source while the image
is built, with the small changes in `patch.py`.

**Where the wiring comes from.** The CF-33's BIOS tables (saved with Pulse on a real CF-33-1, BIOS V1.00L31)
name the parts: power chip `INT3472:05` and sensor `INT3477`. They do not list the power rails or the reset
pins. Those are taken from the two tablets with the same power chip name and layout that Linux supports or has
patches for, the Microsoft Surface Go and the Dell Latitude 5285, which agree with each other:
core 1.2 V, analogue 2.8 V, digital 1.8 V, reset on pin 9 and power-down on pin 7.
It has **not** been confirmed by Panasonic.

So nothing is loaded at start. The modules are kept outside the normal driver folder, and `pulse-rear-camera`
loads them only when someone presses the button in the Camera test. They are not signed, so Secure Boot must be off.

**License.** These drivers change Linux kernel code, so this folder is under the kernel's license, GPL-2.0,
and not under Pulse's MIT License.
