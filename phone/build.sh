#!/bin/bash
# Builds the two helpers of phone-printing.sh and prints the folder they are in.
set -euo pipefail
cd "$(dirname "$0")/.."
# Works without Xcode, or with an Xcode whose licence has not been accepted yet
CLT=/Library/Developer/CommandLineTools
[ -n "${DEVELOPER_DIR:-}" ] || [ ! -d "$CLT" ] || export DEVELOPER_DIR="$CLT"
mkdir -p build/phone
new="$(mktemp -d build/phone.XXXXXX)"        # moved into place, so that two builds cannot mix
trap 'rm -rf "$new"' EXIT
compile() {
  clang++ -arch arm64 -mmacosx-version-min=13.0 -O2 -std=c++17 -fstack-protector-strong -Wall -Wextra \
    -Wno-deprecated-declarations "phone/$1.cpp" -o "$new/$1" -framework CoreFoundation "${@:2}"
}
compile raster-to-pdf -lcups -lcupsimage -framework CoreGraphics & a=$!
compile at-home -framework SystemConfiguration & b=$!
wait $a; wait $b
mv -f "$new"/* build/phone/
echo "$PWD/build/phone"
