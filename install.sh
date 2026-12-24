#!/bin/bash
# Installs the Samsung M2026 driver, and adds the printer if it is connected.
#   ./install.sh                driver, then printer
#   ./install.sh --add-printer  printer only (the driver is already installed)
#   ./install.sh --test-page    prints a test page
# Asks for your Mac password. Run it as yourself, without sudo.
set -euo pipefail
cd "$(dirname "$0")"

# Works without Xcode, or with an Xcode whose licence has not been accepted yet
CLT=/Library/Developer/CommandLineTools
[ -n "${DEVELOPER_DIR:-}" ] || [ ! -d "$CLT" ] || export DEVELOPER_DIR="$CLT"

QUEUE=Samsung_M2026
DEST=/Library/Printers/M2026
PPD=/Library/Printers/PPDs/Contents/Resources/SamsungM2026.ppd

[ "$(id -u)" -ne 0 ] || { echo "Run this without sudo; it asks for your password itself."; exit 1; }

install_driver() {
  [ -x build/rastertoqpdl ] && [ -f build/m2026.ppd ] || ./build.sh
  echo "Installing the driver (your Mac password is needed)..."
  # The print system only runs filters that belong to root and that nobody else can change.
  sudo install -d -o root -g wheel -m 755 "$DEST" "$(dirname "$PPD")"
  sudo install -o root -g wheel -m 755 build/rastertoqpdl uninstall.sh "$DEST/"
  sudo install -o root -g wheel -m 644 LICENSE "$DEST/"
  sudo install -o root -g wheel -m 644 build/m2026.ppd "$PPD"
  codesign --verify "$DEST/rastertoqpdl"
  cupstestppd -q "$PPD"
  echo "Driver installed."
}

find_printer() {
  # The M2026 calls itself "M2020 Series" over USB.
  lpinfo --include-schemes usb -v | sed -n 's/^direct \(usb:\/\/Samsung\/M20[0-9A-Za-z%]*.*\)$/\1/p' | head -1
}

add_printer() {
  [ -f "$PPD" ] || { echo "The driver is not installed yet: run ./install.sh first."; exit 1; }
  local uri
  uri="$(find_printer)"
  if [ -z "$uri" ]; then
    echo "No M2026 found on USB. Connect it, switch it on, then run: ./install.sh --add-printer"
    return "${1:-0}"
  fi
  echo "Found $uri"
  sudo lpadmin -p "$QUEUE" -E -v "$uri" -P "$PPD" -D "Samsung M2026" -o printer-is-shared=false
  echo "Printer added. It is now in the print dialog as \"Samsung M2026\"."
}

test_page() {
  local pdf
  pdf="$(mktemp -d)/M2026-test-page.pdf"
  /usr/bin/python3 tests/make_pdf.py "$pdf" 595 842 1
  lp -d "$QUEUE" -o PageSize=A4 "$pdf"
}

case "${1:-}" in
  "")             install_driver; add_printer ;;
  --add-printer)  add_printer 1 ;;
  --test-page)    test_page ;;
  *)              sed -n '2,6s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
