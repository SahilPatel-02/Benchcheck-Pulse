# Short commands for the Pulse technician console (see pulse-help).
[ -f /etc/bash.bashrc ] && . /etc/bash.bashrc
PS1='pulse> '
API=http://127.0.0.1:8080
alias help-pulse='pulse-help'
alias check='pulse-check'
alias drives='lsblk -d -o NAME,SIZE,MODEL,TRAN; for d in $(lsblk -dn -o NAME | grep -E "^(sd|nvme|mmcblk)"); do echo "== /dev/$d"; smartctl -H -A /dev/$d | tail -n +4; done'
alias logs='journalctl -u pulse -u pulse-kiosk -u pulse-audio -n 60 --no-pager'
alias fix-screen='systemctl restart pulse-kiosk && chvt 1'
alias fix-sound='systemctl restart pulse-audio && echo "Sound system restarted."'
alias save-log='curl -s -X POST $API/api/doctor/action -H "Content-Type: application/json" -d "{\"name\":\"save-log\"}"; echo'
alias back='exit'
