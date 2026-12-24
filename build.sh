#!/bin/bash
# Builds the Samsung M2026 driver for Apple Silicon:
#   build/rastertoqpdl  the print filter (SpliX, with patches/ and src/ applied)
#   build/m2026.ppd     the printer description, from ppd/m2026.drv
# phone/ and menu-bar/ are built by the scripts that install them.
# Needs only Apple's Command Line Tools.
set -euo pipefail
cd "$(dirname "$0")"

# Works without Xcode, or with an Xcode whose licence has not been accepted yet
CLT=/Library/Developer/CommandLineTools
[ -n "${DEVELOPER_DIR:-}" ] || [ ! -d "$CLT" ] || export DEVELOPER_DIR="$CLT"

VENDOR=vendor/splix
BUILD="${BUILD:-build}"             # another folder can be given for test builds
SRC="$BUILD/src"
OBJ="$BUILD/obj"
rm -rf "$SRC" "$OBJ"
mkdir -p "$SRC" "$OBJ"

# vendor/ stays exactly as downloaded: patches are applied to copies.
cp "$VENDOR"/src/*.cpp "$SRC/"
rm "$SRC/pstoqpdl.cpp"          # PostScript wrapper that needs Ghostscript; macOS supplies raster
for p in patches/*.patch; do
  patch --quiet --forward -d "$BUILD" -p1 < "$p"
done
cp src/*.cpp src/*.h "$SRC/"    # our own files; cache.cpp replaces SpliX's

# CACHESIZE: pages kept in memory before the rest go to temporary files.
FLAGS=(-arch arm64 -mmacosx-version-min=13.0 -O2 -g -std=gnu++14 -fstack-protector-strong
       -Wall -Wno-deprecated-declarations -Wno-unused-result -Wno-missing-braces
       -I"$VENDOR/include" -DDISABLE_JBIG -DTHREADS=2 -DCACHESIZE="${CACHESIZE:-30}")
[ -z "${SANITIZE:-}" ] || FLAGS+=(-fsanitize="$SANITIZE" -fno-omit-frame-pointer)

export OBJ
ls "$SRC"/*.cpp | xargs -P 4 -I{} sh -c 'f="$1"; shift; clang++ "$@" -c "$f" -o "$OBJ/$(basename "$f" .cpp).o"' _ {} "${FLAGS[@]}"
clang++ "${FLAGS[@]}" "$OBJ"/*.o -o "$BUILD/rastertoqpdl" -lcups -lcupsimage -lpthread
codesign --force --sign - --identifier local.samsung-m2026.rastertoqpdl "$BUILD/rastertoqpdl"

ppdc -d "$BUILD" ppd/m2026.drv
# The installed filter path is checked by install.sh, not here.
cupstestppd -q -I filters "$BUILD/m2026.ppd" || { cupstestppd -v -I filters "$BUILD/m2026.ppd"; exit 1; }

file "$BUILD/rastertoqpdl"
echo "Built $BUILD/rastertoqpdl and $BUILD/m2026.ppd"
