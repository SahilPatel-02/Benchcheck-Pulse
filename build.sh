#!/bin/bash
# Builds dist/pulse.iso, a bootable USB image (legacy BIOS + UEFI, Secure Boot).
#
#   sudo ./build.sh            first build ~20-40 min, later builds are faster (package cache)
#   DIST=bookworm sudo ./build.sh   to build on Debian 12 instead of 13
#
# Runs on Debian/Ubuntu, in WSL, or in the GitHub Actions workflow.
# The image gets a 3rd partition (FAT32, label PULSEREPORT) where reports are saved;
# Windows can open it like a normal USB drive.
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Please run with sudo:  sudo ./build.sh"; exit 1; }

ROOT="$(cd "$(dirname "$0")" && pwd)"
# Build on the Linux filesystem: building under /mnt/c (Windows drive in WSL) breaks.
WORK="${WORK:-/var/tmp/pulse-build}"
REPORTS_MB="${REPORTS_MB:-512}"
export DIST="${DIST:-trixie}"

echo "==> Installing build tools"
need=""
for pkg in live-build xorriso dosfstools mtools; do
  dpkg -s "$pkg" >/dev/null 2>&1 || need="$need $pkg"
done
if [ -n "$need" ]; then apt-get update && apt-get install -y $need; fi

echo "==> Preparing $WORK (package cache is kept between builds)"
mkdir -p "$WORK"
cd "$WORK"
[ -d config ] && lb clean noauto || true
rm -rf auto config
cp -a "$ROOT/live/auto" "$ROOT/live/config" "$WORK/"

APP="$WORK/config/includes.chroot/opt/pulse"
mkdir -p "$APP"
cp -a "$ROOT/backend" "$ROOT/ui" "$ROOT/profiles" "$ROOT/LICENSE" "$ROOT/THIRD-PARTY-NOTICES.md" "$APP/"
find "$APP" -name '__pycache__' -prune -exec rm -rf {} +

# Files edited on Windows may have CRLF line endings, which break shell scripts.
find "$WORK/auto" "$WORK/config" -type f \( -name '*.sh' -o -name '*.chroot' -o -name '*.binary' -o -name '*.conf' -o -name '*.service' \
  -o -name '*.py' -o -name '*.yaml' -o -name '*.json' -o -name '.bash_profile' -o -name 'pulse-kiosk' -o -name 'pulse-selftest' -o -name 'pulse-audio' -o -name 'pulse-console' -o -name 'pulse-help' -o -name 'pulse-check' -o -name '*.bashrc' \
  -o -path '*/auto/*' \) -exec sed -i 's/\r$//' {} +
chmod +x auto/* config/hooks/normal/*.hook.chroot config/hooks/normal/*.hook.binary config/includes.chroot/usr/local/bin/pulse-*

echo "==> Building the live system ($DIST)"
lb config
lb build

ISO="$(ls -1 "$WORK"/*.iso 2>/dev/null | head -n1)"
[ -n "$ISO" ] || { echo "Build failed: no ISO produced. See $WORK/build.log"; exit 1; }

echo "==> Adding the PULSEREPORT partition (${REPORTS_MB} MB)"
rm -f reports.fat
truncate -s "${REPORTS_MB}M" reports.fat
mkfs.vfat -F 32 -n PULSEREPORT reports.fat >/dev/null
mmd -i reports.fat ::/REPORTS
printf 'Pulse test reports are saved in the REPORTS folder.\r\nOpen the .html files in any web browser.\r\n' > README.txt
mcopy -i reports.fat README.txt ::/README.txt

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/pulse.iso"
rm -f "$OUT"
xorriso -indev "$ISO" -outdev "$OUT" -boot_image any replay \
  -append_partition 3 0x0c reports.fat -padding 0 2>&1 | tail -n 3

echo "==> Partition layout"
xorriso -indev "$OUT" -report_system_area plain 2>/dev/null | grep -Ei 'mbr partition|gpt partname|gpt entry' || true
sha256sum "$OUT" | tee "$OUT.sha256"
echo
echo "Done: $OUT ($(du -h "$OUT" | cut -f1))"
echo "Write it to a USB stick with balenaEtcher, or Rufus in DD mode."
