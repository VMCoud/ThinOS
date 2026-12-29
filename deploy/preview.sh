#!/bin/sh
# Debian 13, regular user, from the extracted ThinOS directory:
#   Existing X desktop: sh deploy/preview.sh --windowed
#   Local text console (unused display): chmod +x deploy/preview.sh thinosd
#   startx "$PWD/deploy/preview.sh" --openbox -- :1
# Use plain openbox only for a fresh X session, not openbox-session/autostart.
# Closing Qt ends this preview and discards its temporary configuration.
set -eu
umask 077

die() { printf '%s\n' "$*" >&2; exit 1; }
[ "$(id -u)" != 0 ] || die '请以普通用户运行预览，不要使用 root。'
[ -n "${DISPLAY:-}" ] || die '需要 X11 DISPLAY，请从桌面或通过 startx 启动。'

wm=no
if [ "${1:-}" = --openbox ]; then wm=yes; shift; fi
if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != --windowed ]; }; then
    die 'usage: preview.sh [--openbox] [--windowed]'
fi
CDPATH='' cd -P "$(dirname "$0")/.."
exec 9<deploy/start
flock -n 9 || die '已有实例运行或正在回滚。'
[ "${PWD##*/}" != ThinOS-linux.disabled ] && [ deploy/start -ef /proc/self/fd/9 ] &&
    [ . -ef "$PWD" ] || die '安装目录已停用或已更换。'
[ -x ./thinosd ] && [ -r web/dist/index.html ] && [ -r desktop/main.py ] ||
    die '请检查 thinosd、web/dist/index.html 和 desktop/main.py。'
if [ "$wm" = yes ]; then command -v openbox >/dev/null || die '需要 openbox。'; fi

tmp=$(CDPATH='' cd -P "${TMPDIR:-/tmp}" && pwd -P)
web=$(CDPATH='' cd -P web/dist && pwd -P)
case "$tmp/" in "$web/"*) die '临时状态目录不能位于 Web 目录内。';; esac

# Don't send the viewer credential to a service already using the preview port.
python3 -I -c '
import socket
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 8765))
' || die '请检查 Python 3 和本机端口 8765 是否可用。'

children=
state=$(mktemp -d "$tmp/thinos-preview.XXXXXXXX")
cleanup() {
    trap '' HUP INT TERM
    for pid in $children; do kill "$pid" 2>/dev/null || :; done
    for pid in $children; do wait "$pid" 2>/dev/null || :; done
    rm -rf -- "$state"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

./thinosd -state "$state" -web web/dist &
daemon=$!
children=$daemon
# The daemon creates viewer.token before opening its database and listening.
tries=0
until [ -s "$state/viewer.token" ] && python3 -I -c '
import socket
socket.create_connection(("127.0.0.1", 8765), timeout=0.25).close()
' 2>/dev/null; do
    kill -0 "$daemon" 2>/dev/null || die '配置服务启动失败。'
    [ "$tries" -lt 50 ] || die '等待配置服务超时。'
    tries=$((tries + 1))
    sleep 0.1
done
kill -0 "$daemon" 2>/dev/null || die '配置服务已退出。'

if [ "$wm" = yes ]; then
    openbox --sm-disable &
    children="$! $children"
fi
QT_QPA_PLATFORM=xcb python3 -I desktop/main.py --viewer-file "$state/viewer.token" "$@" &
qt=$!
children="$qt $children"
wait "$qt"
