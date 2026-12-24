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
  # The menu bar icon and phone printing belong to the user, not to root
  home="$(eval echo "~${SUDO_USER:-root}")"
  menu_bar="$home/Applications/Samsung M2026.app/Contents/Resources/menu-bar.sh"
  [ ! -f "$menu_bar" ] || sudo -u "$SUDO_USER" -H "$menu_bar" remove >/dev/null
  phone="$home/Library/Application Support/Samsung M2026/phone-printing.sh"
  [ ! -f "$phone" ] || sudo -u "$SUDO_USER" -H "$phone" off
  if [ -f "$(dirname "$phone")/home-network" ]; then
    sudo -u "$SUDO_USER" rm -f "$(dirname "$phone")/home-network"
    sudo -u "$SUDO_USER" rmdir "$(dirname "$phone")"
  fi
  rm -f /Library/Printers/PPDs/Contents/Resources/SamsungM2026.ppd
  rm -f /Library/Printers/M2026/rastertoqpdl /Library/Printers/M2026/LICENSE /Library/Printers/M2026/uninstall.sh
  rmdir /Library/Printers/M2026
  echo "Samsung M2026 driver removed."
}
main "$@"
