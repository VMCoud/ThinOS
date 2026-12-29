#!/bin/sh
# No boot files are modified by this release. Keep data and tokens untouched.
set -eu
root=$(CDPATH='' cd -P "$(dirname "$0")/.." && pwd -P)
[ "${root##*/}" = ThinOS-linux ] && [ -x "$root/thinosd" ] || exit 1
exec 9<"$root/deploy/start"
flock -n 9 || { printf '%s\n' '请先退出 ThinOS 和管理服务。' >&2; exit 1; }
[ "$root/deploy/start" -ef /proc/self/fd/9 ] || exit 1
for exe in /proc/[0-9]*/exe; do
    if [ "$(readlink "$exe" || :)" = "$root/thinosd" ]; then
        printf '%s\n' '请先退出 ThinOS 和管理服务。' >&2
        exit 1
    fi
done
target="$root.disabled"
[ ! -e "$target" ] && [ ! -L "$target" ] || exit 1
mv -T -n -- "$root" "$target"
[ ! -e "$root" ]
printf '已停用：%s。用户数据未改动。\n' "$target"
