#!/usr/bin/env bash
# Boot a BootPulse image in a window to look around (Linux / WSL2 with a display).
#   dev/boot-vm.sh dist/bootpulse.iso [uefi]
set -euo pipefail
ISO="${1:-dist/bootpulse.iso}"
args=(-m 4096 -smp 2 -machine q35 -vga std -device intel-hda -device hda-duplex
      -drive "file=$ISO,format=raw,media=disk,if=none,id=stick" -device qemu-xhci -device usb-storage,drive=stick,bootindex=0)
[ -w /dev/kvm ] && args+=(-accel kvm -cpu host)
if [ "${2:-}" = "uefi" ]; then
  fw=$(ls /usr/share/OVMF/OVMF_CODE*.fd 2>/dev/null | head -1)
  [ -n "$fw" ] && args+=(-drive "if=pflash,format=raw,readonly=on,file=$fw")
fi
exec qemu-system-x86_64 "${args[@]}"
