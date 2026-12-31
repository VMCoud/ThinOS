#!/bin/sh
# Debian overlayroot reads overlayroot.local.conf from the lower filesystem at boot.
set -eu
config=/etc/overlayroot.local.conf
case "${1:-status}" in
    status)
        findmnt -no SOURCE,FSTYPE /
        if [ -f "$config" ]; then cat "$config"; fi
        exit 0 ;;
    enable|maintenance) ;;
    *) echo 'Usage: protect.sh status|enable|maintenance' >&2; exit 2 ;;
esac
test "$(id -u)" = 0
test -x /usr/sbin/overlayroot-chroot
if [ "$(findmnt -no FSTYPE /)" = overlay ]; then
    test "$1" = maintenance
    exec overlayroot-chroot /bin/sh /opt/ThinOS-linux/deploy/protect.sh maintenance
fi
if [ -e "$config" ] && ! grep -qx '# ThinOS managed' "$config"; then
    echo 'Existing overlayroot policy found' >&2
    exit 1
fi
if [ "$1" = enable ]; then
    lsinitramfs "/boot/initrd.img-$(uname -r)" | grep -q 'scripts/init-bottom/overlayroot'
    value='tmpfs:recurse=0,swap=0'
else
    value=''
fi
tmp=$(mktemp /etc/.thinos-overlay.XXXXXX)
trap 'rm -f "$tmp"' EXIT
printf '# ThinOS managed\noverlayroot="%s"\n' "$value" > "$tmp"
mv -f "$tmp" "$config"
echo 'ThinOS policy saved. Reboot to apply.'
