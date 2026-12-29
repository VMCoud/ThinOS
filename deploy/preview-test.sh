#!/bin/sh
# Offline smoke test: only fixture executables, no real display, socket or Qt.
set -eu
umask 077
CDPATH='' cd -P "$(dirname "$0")/.."
sh -n deploy/preview.sh
[ "$(id -u)" != 0 ] || { printf '%s\n' 'Run tests as a regular user.' >&2; exit 1; }
mkdir -p ../ThinOS-evidence
work=$(cd -P ../ThinOS-evidence && mktemp -d "$PWD/preview-test.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
app="$work/test app"
mkdir -p "$app/deploy" "$app/desktop" "$app/web/dist" "$work/bin" "$work/tmp"
cp deploy/preview.sh deploy/start "$app/deploy/"
: > "$app/desktop/main.py"
: > "$app/web/dist/index.html"

cat > "$app/thinosd" <<'SH'
#!/bin/sh
set -eu
[ "$#" = 4 ] && [ "$1" = -state ] && [ "$3" = -web ] && [ "$4" = web/dist ] || exit 10
[ -d "$2" ] && [ -r "$4/index.html" ] || exit 11
case "$2" in "$TMPDIR"/thinos-preview.*) ;; *) exit 12;; esac
if [ "$(uname -s)" = Linux ]; then [ "$(stat -c %a "$2")" = 700 ]; fi
printf '%s\n' "$2" > "$work/state"
printf '%s\n' "$$" > "$work/daemon"
[ "$mode" != fail ] || exit 13
printf 'fixture\n' > "$2/viewer.token"
exec sleep 60
SH

cat > "$work/bin/openbox" <<'SH'
#!/bin/sh
[ "$*" = --sm-disable ] || exit 14
printf '%s\n' "$$" > "$work/wm"
exec sleep 60
SH

cat > "$work/bin/python3" <<'SH'
#!/bin/sh
set -eu
[ "$1" = -I ]
if [ "$2" = -c ]; then exit 0; fi
[ "$2" = desktop/main.py ]
[ "$3" = --viewer-file ]
[ "$4" = "$(cat "$work/state")/viewer.token" ]
[ -s "$4" ]
[ "$QT_QPA_PLATFORM" = xcb ]
case "$mode" in
    window) [ "$#" = 5 ]; [ "$5" = --windowed ]; [ ! -e "$work/wm" ];;
    fresh) [ "$#" = 4 ]; sleep 0.2; [ -s "$work/wm" ];;
    *) exit 15;;
esac
printf '%s\n' "$mode" > "$work/gui"
if [ "$mode" = fresh ]; then exit 23; fi
SH
chmod +x "$app/thinosd" "$work/bin/python3" "$work/bin/openbox"
export work PATH="$work/bin:$PATH" TMPDIR="$work/tmp" DISPLAY=:99
cd "$work"
preview() { sh "$app/deploy/preview.sh" "$@"; }
check_cleanup() {
    [ ! -e "$(cat "$work/state")" ]
    for f in "$work/daemon" "$work/wm"; do
        if [ -s "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null; then
            printf 'Child still running: %s\n' "$f" >&2
            exit 1
        fi
    done
}
export mode=window
preview --windowed
[ "$(cat "$work/gui")" = window ]
check_cleanup

mode=fresh
rc=0
preview --openbox || rc=$?
[ "$rc" = 23 ]
[ "$(cat "$work/gui")" = fresh ]
check_cleanup

mode=fail
rm -f "$work/gui" "$work/state"
if preview 2>"$work/error"; then exit 1; fi
[ -s "$work/state" ]
[ ! -e "$work/gui" ]
check_cleanup
mode=window
rm -f "$work/state"
if TMPDIR="$app/web/dist" preview --windowed 2>"$work/error"; then exit 1; fi
[ ! -e "$work/state" ]
printf '%s\n' 'PASS: existing DISPLAY, Openbox, Qt exit status, daemon failure, cleanup, web isolation'
