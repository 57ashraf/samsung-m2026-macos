# Notes for adapting this driver

For people and AI coding tools. The README says what works; this says how, and what to watch for.

## How it fits together

`build.sh` copies `vendor/splix/src`, applies `patches/*.patch`, then copies `src/` over it. Never
edit `vendor/`: change `src/` or add a patch. `install.sh` installs what is in `build/` and only
builds if that is empty, so run `./build.sh` after every change.

## Another printer

1. Ask the printer what it speaks: `lpinfo -l --include-schemes usb -v`. In the `device-id`,
   `CMD` must contain `SPL`. The M2026 says `MDL:M2020 Series` and `CID:SA_SPLV3_BW`.
2. Find the model in `vendor/splix/ppd/*.drv.in`. Its entry and the `.defs` files it imports give
   the `QPDL` attributes, the PJL lines and the compression.
3. Copy those values into `ppd/m2026.drv` (or a new file): `1284DeviceID`, `Product`, paper sizes,
   `Throughput`, `Attribute QPDL ...`, and the compression number (`cupsCompression`).
4. In `install.sh`, change `find_printer`, `QUEUE` and `DEST`. The path in `DEST` is also in the
   `Filter` line of the `.drv` file and in `uninstall.sh`.
5. `tests/decode.py` only accepts what an M2026 should get. Change its paper table, compression
   type and header checks for your printer. Do not loosen them just to make the tests pass.

Models with `SpecialBandWidth "True"` need every band exactly as wide as Samsung's driver makes it;
SpliX's notes say the M2026 does not work otherwise. The widths are in `_get2020BandWidthInB` in `vendor/splix/src/compress.cpp`.

What will need more than settings:

- **Compression 19 (0x13) or JBIG:** this build leaves JBIG out (`-DDISABLE_JBIG`). You need jbigkit.
- **Colour printers:** the grey path here handles one 8-bit grey plane. Colour has to go through
  SpliX's own 1-bit path or get its own dots.
- **Built-in two-sided printing:** the header patch was only checked for one-sided pages.
- **Intel Macs:** `build.sh` builds for arm64 only.

## Things that cost time

- The print system only runs filters owned by root that nobody else can write to.
- Filters may not write to `/tmp`. Use `$TMPDIR`, which the print system sets.
- Asked for 1-bit pages, macOS scatters single dots, and toner spread turns 30% grey almost black.
  Asking for 8-bit grey (`cupsColorSpace 18`) fixes that and keeps text edges sharp.
- `ppdc` has no name for colour space 18 and silently writes `-1`. Give it the number.
- The PPD `Version` must stay `2.0.0`; SpliX refuses anything else.
- With two-sided on, macOS adds a blank page when the number of pages is odd, except for a
  single page.
- SpliX's own `cache.cpp` can lose a wake-up and wait forever on jobs of more than about 30 pages.
  It is rare (1 run in 24), so test long jobs many times.
- iPhones only print over an encrypted connection (`ipps`), so test with that and through the Mac's
  address on the network, not `localhost`. `ippeveprinter` options `-K` and `-n` each broke this.
- `ippeveprinter -P` offers phones PDF, JPEG, URF, PWG Raster and PostScript, and `-f` cannot narrow that
  down. macOS can make URF and PWG Raster but not print them, hence `phone/raster-to-pdf.cpp`.
- The Wi-Fi name is hidden from programs without location access. `phone/at-home.cpp` uses the router's
  hardware address from the system's network settings instead (`ARPResolvedHardwareAddress`).
- Toner level: vendor request `c1 02`, 8 bytes back, percentage in byte 4 (`toner(in:)` in
  `menu-bar/main.swift`). It works while the printer sleeps. trapped/wifi-printer found that some larger
  status requests leave the printer silent until it is switched off and on, so only this one is used.
- The menu bar app is AppKit because SwiftUI's macros do not come with the Command Line Tools.
- After Xcode is installed, `clang` and `/usr/bin/python3` stop until its licence is accepted.
  `export DEVELOPER_DIR=/Library/Developer/CommandLineTools` avoids that.
- The tests stop a job after 15 seconds. On a very busy Mac, set `STUCK_AFTER=100`.

## Tuning greys

`src/halftone.cpp` has two settings: `CELL` (dot size) and the power in `Halftone::Halftone()`
(brightness; higher is lighter). Print boxes of known dot shares, photograph them in even light and
compare. Phone cameras make mid-greys look darker than they are, so print stripes of known width
next to them as a reference.

## Before you print

Run `tests/run.py`, then look at the page as an image: `tests/decode.py JOB PNG_PREFIX`. After
installing, `tests/print_system.py` sends jobs through the real print system to a stand-in printer.
Then print one page, not fifty.
