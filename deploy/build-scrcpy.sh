#!/bin/sh
set -eu

out=${1:-release}
deploy=$(dirname "$0")
mkdir -p "$out"
work=$(mktemp -d "$out/.scrcpy.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
src="$out/scrcpy-5.2.tar.gz"
if [ ! -f "$src" ]; then
    curl -fL --retry 3 -o "$work/source.tar.gz" \
        https://codeload.github.com/Genymobile/scrcpy/tar.gz/refs/tags/v5.2
    src="$work/source.tar.gz"
fi
echo "c920f5d70b2eec242cf8f227e68ad01a8e75e2e7328ee579940d937986f2ff34  $src" | sha256sum -c -
tar -xzf "$src" -C "$work"
tree="$work/scrcpy-5.2"
patch -d "$tree" -p1 < "$deploy/scrcpy-auto-fit.patch"
meson setup "$work/build" "$tree" --buildtype=release -Db_ndebug=true \
    -Dcompile_server=false -Dportable=true -Dv4l2=false
meson compile -C "$work/build"
client="$work/build/app/scrcpy"
"$client" --render-fit=auto --version
install -m 755 "$client" "$work/scrcpy"
mv -f "$work/scrcpy" "$out/scrcpy"
