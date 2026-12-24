#!/bin/bash
# Builds build/raster-to-pdf and prints where it is. The other scripts run this when they need it.
set -euo pipefail
cd "$(dirname "$0")/.."
# Works without Xcode, or with an Xcode whose licence has not been accepted yet
CLT=/Library/Developer/CommandLineTools
[ -n "${DEVELOPER_DIR:-}" ] || [ ! -d "$CLT" ] || export DEVELOPER_DIR="$CLT"
mkdir -p build
new="$(mktemp build/raster-to-pdf.XXXXXX)"      # moved into place, so that two builds cannot mix
trap 'rm -f "$new"' EXIT
clang++ -arch arm64 -mmacosx-version-min=13.0 -O2 -std=c++17 -fstack-protector-strong -Wall -Wextra \
  -Wno-deprecated-declarations phone/raster-to-pdf.cpp -o "$new" \
  -lcups -lcupsimage -framework CoreGraphics -framework CoreFoundation
chmod 755 "$new"
mv -f "$new" build/raster-to-pdf
echo "$PWD/build/raster-to-pdf"
