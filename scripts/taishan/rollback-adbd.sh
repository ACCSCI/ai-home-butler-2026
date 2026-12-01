#!/bin/sh
set -eu
systemctl stop nano-adbd-apply.timer 2>/dev/null || true
rm -f /etc/systemd/system/adbd.service.d/usb-only.conf
systemctl daemon-reload
systemctl restart adbd.service
