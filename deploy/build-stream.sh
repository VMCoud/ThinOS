#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
out=$(cd "${1:?provide release directory with MoonlightSrc.tar.gz}" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$out"
echo '217afac54e4f8734f3d97b32cb8c8b46b677e87f25b77c945343dd06f359e189  MoonlightSrc.tar.gz' | sha256sum -c -
tar -xzf MoonlightSrc.tar.gz -C "$work" moonlight-common-c/moonlight-common-c
cmake -S "$root/stream" -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
    -DMOONLIGHT_DIR="$work/moonlight-common-c/moonlight-common-c"
cmake --build "$work/build" -j "${JOBS:-2}"
ctest --test-dir "$work/build" --output-on-failure
"$work/build/thinos-stream" --version
install -m755 "$work/build/thinos-stream" "$out/thinos-stream"
