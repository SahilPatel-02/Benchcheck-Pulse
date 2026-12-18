# On the first console, run the BenchCheck dashboard forever.
# Other consoles (Ctrl+Alt+F2) give a normal shell for troubleshooting.
if [ -z "$WAYLAND_DISPLAY" ] && [ "$(tty)" = "/dev/tty1" ]; then
  setterm --blank 0 --powerdown 0 2>/dev/null
  while true; do
    /usr/local/bin/benchcheck-kiosk
    sleep 1
  done
fi
[ -f ~/.bashrc ] && . ~/.bashrc
