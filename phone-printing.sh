#!/bin/bash
# Lets iPhones, iPads and other AirPrint devices on your Wi-Fi print to the M2026 through this Mac.
#   ./phone-printing.sh on       starts it now, and again every time you log in
#   ./phone-printing.sh off      stops it and removes it, but remembers which network is home
#   ./phone-printing.sh home     makes the network you are on now your home network
#   ./phone-printing.sh status   says whether it is on
# It only works on your home network, which is the one you first turn it on in, and pauses on others.
# No password needed. While it is on, ANYONE on your home network can print, and the Mac has to be
# awake and logged in. Two-sided printing is not offered: the paper has to be put back by hand.
#
# How it works: ippeveprinter, which is part of macOS, announces an AirPrint printer. For every job
# it runs this same script with the received file, which puts it in the normal print queue.
# Phones send PDF, JPEG or finished page images (URF or PWG Raster). macOS cannot print page images,
# so raster-to-pdf (phone/) turns them into a PDF first. at-home (also phone/) stops ippeveprinter
# whenever the Mac is not on the home network, which it knows by the hardware address of the router.
set -euo pipefail

QUEUE="${M2026_QUEUE:-Samsung_M2026}"
PPD=/Library/Printers/PPDs/Contents/Resources/SamsungM2026.ppd
NAME="Samsung M2026 (Mac)"
PORT="${M2026_PORT:-8626}"
LABEL="${M2026_LABEL:-local.samsung-m2026.phone-printing}"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
SUPPORT="${M2026_SUPPORT:-$HOME/Library/Application Support/Samsung M2026}"
SPOOL="${M2026_SPOOL:-$HOME/Library/Caches/$LABEL}"
ANNOUNCE="${M2026_ANNOUNCE:-_universal}"     # "off" for tests: not announced on the network
LOG="${M2026_LOG:-$HOME/Library/Logs/$LABEL.log}"
DOMAIN="gui/$(id -u)"
HOME_NETWORK="$SUPPORT/home-network"

# iPhones only print over an encrypted connection. ippeveprinter makes the certificate itself and
# keeps it in ~/.cups/ssl.keychain. Two of its options look useful but break this: with -K (another
# place for the certificate) encryption fails, and with -n (a fixed name) it may only listen on the
# Mac itself, not on the network.
# It offers phones PDF, JPEG, URF, PWG Raster and PostScript. print_job handles all but PostScript,
# which macOS cannot print any more; it cannot be left out, because -f does not work together with -P.
SERVER=(/usr/bin/ippeveprinter --no-web-forms -r "$ANNOUNCE" -p "$PORT" -d "$SPOOL"
        -P "$SUPPORT/phone.ppd" -c "$SUPPORT/phone-printing.sh" "$NAME")

is_on() { launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; }
at_home() { [ -x "$SUPPORT/at-home" ] && "$SUPPORT/at-home" "$HOME_NETWORK"; }

# launchctl returns before the old one has quit, and until then a new one cannot start
stop() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  local started=$SECONDS
  while is_on && [ $((SECONDS - started)) -lt 10 ]; do sleep .2; done
}

turn_off() {
  stop
  rm -f "$AGENT" "$SUPPORT"/{phone-printing.sh,raster-to-pdf,at-home,phone.ppd} "$LOG" "$LOG.debug"
  rmdir "$SUPPORT" 2>/dev/null || true
  rm -rf "${SPOOL:?}"
}

prepare() {
  [ -f "$PPD" ] && lpstat -p "$QUEUE" >/dev/null 2>&1 ||
    { echo "Set up the printer first: ./install.sh"; exit 1; }
  mkdir -p "$SUPPORT" "$SPOOL" "$(dirname "$AGENT")" "$(dirname "$LOG")"
  chmod 700 "$SPOOL"
  if [ ! "$0" -ef "$SUPPORT/phone-printing.sh" ]; then
    local here helpers
    here="$(cd "$(dirname "$0")" && pwd)"
    helpers="$here"                          # next to this script in the menu bar app, else built now
    [ -f "$helpers/at-home" ] || helpers="$("$here/phone/build.sh")"
    install -m 755 "$helpers/raster-to-pdf" "$helpers/at-home" "$SUPPORT/"
    install -m 755 "$0" "$SUPPORT/phone-printing.sh"
  fi
  # The printer description without the two-sided option
  sed -e '/^\*OpenUI \*Duplex/,/^\*CloseUI: \*Duplex/d' -e '/^\*DefaultDuplex/d' "$PPD" > "$SUPPORT/phone.ppd"
}

remember_home() {
  local router
  router="$("$SUPPORT/at-home")"
  [[ "$router" =~ ^[0-9A-Za-z:.-]+$ ]] ||
    { echo "Connect this Mac to your home network, and to no other, then try again."; return 1; }
  (umask 077; echo "$router" > "$HOME_NETWORK")
  echo "The network you are on now counts as your home network."
}

# Connects the way a phone does: encrypted, and to the address on the network
phones_can_connect() {
  local address
  address="$(ipconfig getifaddr "$(route -n get default 2>/dev/null | awk '/interface:/ {print $2}')" 2>/dev/null)" ||
    address=localhost
  # At most 3 seconds: another program on this port may accept the connection and never answer
  echo | perl -e 'alarm 3; exec @ARGV' openssl s_client -connect "$address:$PORT" 2>/dev/null |
    grep -q 'BEGIN CERTIFICATE'
}

turn_on() {
  stop
  prepare
  [ -s "$HOME_NETWORK" ] || remember_home || { turn_off; exit 1; }
  rm -f "$LOG.debug" "$SPOOL"/*.prn "$SPOOL"/page.*
  plutil -create xml1 "$AGENT"
  plutil -insert Label -string "$LABEL" "$AGENT"
  plutil -insert RunAtLoad -bool true "$AGENT"
  plutil -insert KeepAlive -bool true "$AGENT"
  if [ -n "${M2026_DEBUG:-}" ]; then         # for finding faults: logs every request
    SERVER=("${SERVER[0]}" -vv "${SERVER[@]:1}")
    plutil -insert StandardErrorPath -string "$LOG.debug" "$AGENT"
  fi
  plutil -insert ProgramArguments -array "$AGENT"
  for arg in "$SUPPORT/at-home" "$HOME_NETWORK" "${SERVER[@]}"; do plutil -insert ProgramArguments -string "$arg" -append "$AGENT"; done
  launchctl bootstrap "$DOMAIN" "$AGENT" ||
    { turn_off; echo "macOS did not start it, so it was turned off again. Please try once more."; exit 1; }
  local started=$SECONDS
  while [ $((SECONDS - started)) -lt 15 ]; do
    at_home || { status; return; }
    phones_can_connect && { echo "On. Your phone now sees \"$NAME\" when you print."; return; }
    sleep 1
  done
  turn_off
  echo "It did not start properly, so it was turned off again. Is another program using port $PORT?"; exit 1
}

status() {
  if ! is_on; then echo "Off."
  elif at_home; then echo "On: phones see \"$NAME\"."
  else echo "On, but paused: this Mac is not on your home network."; fi
}

# Run by ippeveprinter. What arrives comes from the network: only pass on what is checked here.
print_job() {
  file="$1"
  pdf=""
  local type="${CONTENT_TYPE:-unknown}" copies="${IPP_COPIES:-1}" size="${IPP_MEDIA:-}"
  local options=()
  umask 077
  # ippeveprinter would keep the document for a while, and an empty .prn file with its name for
  # good. lp makes its own copy, which macOS deletes.
  trap '[ -z "$pdf" ] || rm -f "$pdf"
        [ "$(dirname "$file")" != "$SPOOL" ] || rm -f "$file" "${file%.*}.prn"' EXIT
  say() { echo "$(date '+%F %T') $*" >> "$LOG"; }
  case "$type" in
    application/pdf) ;;
    image/jpeg) options+=(-o fit-to-page) ;;
    image/urf|image/pwg-raster)
      pdf="$(mktemp "$SPOOL/page.XXXXXX")"
      "$(dirname "$0")/raster-to-pdf" "$file" "$pdf" 2>>"$LOG" ||
        { say "refused: damaged $type"; echo "ERROR: Cannot read this file" >&2; exit 1; } ;;
    *) say "refused: cannot print $type"; echo "ERROR: Cannot print this kind of file" >&2; exit 1 ;;
  esac
  [[ "$copies" =~ ^[1-9][0-9]?$ ]] || copies=1
  # Phones may give the size only in hundredths of a millimetre, inside media-col
  if [ -z "$size" ] && [[ "${IPP_MEDIA_COL:-}" =~ x-dimension=([0-9]{4,5}).*y-dimension=([0-9]{4,5}) ]]; then
    size="$(printf 'om_phone_%d.%02dx%d.%02dmm' $((10#${BASH_REMATCH[1]} / 100)) $((10#${BASH_REMATCH[1]} % 100)) \
                                                $((10#${BASH_REMATCH[2]} / 100)) $((10#${BASH_REMATCH[2]} % 100)))"
  fi
  [[ "$size" =~ ^[A-Za-z0-9._-]+$ ]] && options+=(-o "media=$size")
  if /usr/bin/lp -d "$QUEUE" -n "$copies" -t "From phone" "${options[@]+"${options[@]}"}" -- "${pdf:-$file}" >/dev/null 2>>"$LOG"; then
    say "printed: $type, $(stat -f %z "$file") bytes, $copies copies, ${size:-standard size}"
  else
    say "failed: lp did not accept the job"; echo "ERROR: The Mac did not accept the job" >&2; exit 1
  fi
}

case "${1:-}" in
  on)     turn_on ;;
  off)    turn_off; echo "Off. Phones no longer see the printer." ;;
  home)   prepare; remember_home; ! is_on || launchctl kickstart -k "$DOMAIN/$LABEL" ;;
  status) status ;;
  run)    # in this window, without turning it on; for tests
          prepare; [ -s "$HOME_NETWORK" ] || remember_home
          exec "$SUPPORT/at-home" "$HOME_NETWORK" "${SERVER[@]}" ;;
  /*)     print_job "$1" ;;
  *)      sed -n '2,10s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
