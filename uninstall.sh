#!/bin/bash
# Removes the Samsung M2026 driver and every printer that uses it.
# Usage: sudo /Library/Printers/M2026/uninstall.sh
set -uo pipefail
main() {
  [ "$(id -u)" -eq 0 ] || { echo "Run this with sudo."; exit 1; }
  for ppd in /etc/cups/ppd/*.ppd; do
    [ -f "$ppd" ] && grep -q '/Library/Printers/M2026/rastertoqpdl' "$ppd" || continue
    queue="$(basename "$ppd" .ppd)"
    lpadmin -x "$queue" && echo "Removed printer $queue"
  done
  rm -f /Library/Printers/PPDs/Contents/Resources/SamsungM2026.ppd
  rm -f /Library/Printers/M2026/rastertoqpdl /Library/Printers/M2026/LICENSE /Library/Printers/M2026/uninstall.sh
  rmdir /Library/Printers/M2026
  echo "Samsung M2026 driver removed."
}
main "$@"
