#!/bin/sh
# Run only in the freshly installed target, after the bootloader is installed.
set -eu
theme=/usr/share/plymouth/themes/thinos
install -d "$theme" /etc/plymouth /etc/default/grub.d /etc/systemd/system/plymouth-quit.service.d
install -m 644 /opt/ThinOS-linux/deploy/plymouth/* "$theme/"

# Keep the distribution's unlock prompt when an encrypted volume needs input.
if grep -Eq '^[[:space:]]*[^#[:space:]]' /etc/crypttab 2>/dev/null; then
    exit 0
fi
cat > /etc/plymouth/plymouthd.conf <<'EOF'
[Daemon]
Theme=thinos
ShowDelay=0
EOF
cat > /etc/default/grub.d/99-thinos.cfg <<'EOF'
GRUB_TIMEOUT_STYLE=hidden
GRUB_TIMEOUT=1
GRUB_GFXPAYLOAD_LINUX=keep
GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT quiet splash loglevel=3 systemd.show_status=false rd.systemd.show_status=false udev.log_level=err vt.global_cursor_default=0"
EOF
cat > /etc/systemd/system/plymouth-quit.service.d/90-thinos.conf <<'EOF'
[Service]
ExecStart=
ExecStart=-/usr/bin/plymouth quit --retain-splash
EOF
update-initramfs -u -k all
update-grub
grub-script-check /boot/grub/grub.cfg
