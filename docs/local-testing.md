# Testing BootPulse without GitHub Actions

GitHub Actions is only one way to build and test. You can do all of it on your own PC. From quickest to slowest:

## 1. Look at the screens (1 minute, any PC)

```
pip install fastapi uvicorn pyyaml jinja2 qrcode
python dev/demo_server.py
```

Open http://127.0.0.1:8090. You get the real dashboard with a **pretend Dell laptop**, so you can check the
layout, the parts and QR labels page, the screen guide and the grading. The keyboard, sound and drive tests need
the real image (they talk to real hardware).

## 2. Run the automatic tests (10 seconds)

```
pip install pytest pyyaml jinja2 fastapi httpx qrcode
python -m pytest tests
```

(The QR scan tests also use Node.js. They are skipped if Node is not installed.)

## 3. Build the image and boot it in a virtual machine (about 40 minutes the first time)

Needs Linux. On Windows use WSL (see the README, step 1).

```
sudo ./build.sh                       # makes dist/bootpulse.iso
sudo apt install qemu-system-x86 ovmf
python3 ci/vm-boot-test.py dist/bootpulse.iso --firmware uefi    # the same boot test the cloud runs
dev/boot-vm.sh dist/bootpulse.iso     # or: open it in a window and click around
```

On Windows without WSL you can install QEMU (https://www.qemu.org/download/#windows) and run
`qemu-system-x86_64 -m 4096 -drive file=dist\bootpulse.iso,format=raw,media=disk` to see the boot.
VMs have no real keyboard LEDs, battery or sensors, so the final check is always the pen drive in a real laptop.

## 4. Flash and try it on a real laptop

balenaEtcher (or Rufus in "DD Image" mode), then boot the laptop from the stick. Nothing is written to the laptop's drive.

## GitHub storage

The private repo has a small storage allowance and one image is about 1.7 GB, so the workflow:

- does **not** store the image as an artifact at all. The build hands it to the test jobs through a temporary
  Release (`ci-<number>`), which does not count against the allowance, and deletes it when the tests finish;
- publishes the tested image to the **Releases** page (`latest-build`) when you start the workflow by hand
  (Actions, then *build-image*, then *Run workflow*);
- keeps only the small VM logs and screenshots, for 3 days.

If Actions ever says the storage is full, delete old artifacts: repository **Settings, then Actions, then General**
shows usage, and each finished run has a bin icon next to its artifacts.
