#!/bin/bash
# A printer icon in the menu bar, to switch phone printing and print test pages without Terminal.
#   ./menu-bar.sh install   builds it, puts it in your own Applications folder and opens it
#   ./menu-bar.sh build     only builds it, in build/
#   ./menu-bar.sh remove    quits and deletes it
# No password needed. Printing works the same with or without it.
set -euo pipefail

NAME="Samsung M2026"
ID=local.samsung-m2026.menu-bar
INSTALLED="$HOME/Applications/$NAME.app"

build() {
  cd "$(dirname "$0")"
  # Works without Xcode, or with an Xcode whose licence has not been accepted yet
  local clt=/Library/Developer/CommandLineTools
  [ -n "${DEVELOPER_DIR:-}" ] || [ ! -d "$clt" ] || export DEVELOPER_DIR="$clt"
  local app="build/$NAME.app"
  rm -rf "$app"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  swiftc -O -target arm64-apple-macos13.0 menu-bar/main.swift -o "$app/Contents/MacOS/$NAME"
  local helpers
  helpers="$(phone/build.sh)"
  install -m 755 phone-printing.sh menu-bar.sh "$helpers"/* "$app/Contents/Resources/"
  /usr/bin/python3 tests/make_pdf.py "$app/Contents/Resources/test-page.pdf" 595 842 1
  local info="$app/Contents/Info.plist"
  plutil -create xml1 "$info"
  plutil -insert CFBundleIdentifier -string "$ID" "$info"
  plutil -insert CFBundleName -string "$NAME" "$info"
  plutil -insert CFBundleExecutable -string "$NAME" "$info"
  plutil -insert CFBundlePackageType -string APPL "$info"
  plutil -insert CFBundleShortVersionString -string 1.0 "$info"
  plutil -insert CFBundleVersion -string 1 "$info"
  plutil -insert LSMinimumSystemVersion -string 13.0 "$info"
  plutil -insert LSUIElement -bool true "$info"        # menu bar only: no Dock icon
  codesign --force --sign - "$app"
}

install_app() {
  build
  if [ -d "$INSTALLED" ]; then
    "$INSTALLED/Contents/MacOS/$NAME" --remove
    rm -rf "$INSTALLED"
  fi
  mkdir -p "$HOME/Applications"
  cp -R "build/$NAME.app" "$INSTALLED"
  open "$INSTALLED"
  local phone="$INSTALLED/Contents/Resources/phone-printing.sh"
  [ "$("$phone" status)" = "Off." ] || "$phone" on          # so that it runs this version too
  echo "Done. Look for the printer icon at the top right of your screen."
}

remove_app() {
  if [ -d "$INSTALLED" ]; then
    "$INSTALLED/Contents/MacOS/$NAME" --remove --login || true
    rm -rf "$INSTALLED"
  fi
  defaults delete "$ID" 2>/dev/null || true
  rm -f "$HOME/Library/Preferences/$ID.plist"
  echo "The menu bar icon is removed."
  local phone="$HOME/Library/Application Support/Samsung M2026/phone-printing.sh"
  if [ -x "$phone" ] && [ "$("$phone" status)" != "Off." ]; then
    echo "Phone printing is still on. To turn it off: \"$phone\" off"
  fi
}

main() {
  case "${1:-}" in
    install) install_app ;;
    build)   build ;;
    remove)  remove_app ;;
    *)       sed -n '2,6s/^# \{0,1\}//p' "$0"; exit 2 ;;
  esac
}
main "$@"
exit
