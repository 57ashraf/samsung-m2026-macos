# Samsung M2026 driver for macOS on Apple Silicon

Lets a USB-only Samsung Xpress M2026 print from any Mac app. Built for macOS 27, where
Samsung's own Intel-only driver no longer runs. Unofficial: not made or supported by Samsung.

```
Any app -> PDF -> cgpdftoraster (Apple) -> rastertoqpdl (this driver) -> USB -> printer
```

## What has been tested

One M2026 over USB, on one M1 MacBook Air with macOS 27.3.

| | Status |
|---|---|
| Text, lines, scale | Right on paper |
| Greys | Right on paper, except that the lightest (10%) print a little dark |
| Two-sided by hand | Right on paper: order, sides and orientation, with a 4-page document |
| Long jobs (up to 65 pages) | Checked by software only |
| Printing from a phone | A document and a photo printed from an iPhone, which sent both as PDF. The other kinds of file phones may send are checked by software only, with jobs sent from the Mac itself. No Android phone has been tried |
| Pausing phone printing away from home | Works: the Mac joined an iPhone hotspot and came back. Being on two networks at once is only checked with pretend networks |
| Menu bar icon | Its items work through a test option. macOS lists its request to stay awake on the charger. The question it asks when you quit has not been tried |
| Toner level | Read from the printer (33%, asleep). The low and empty warnings are only checked with made-up replies |
| M2020, M2022 and others that call themselves "M2020 Series" | Not tried. They may well work |
| Other models | Need changes, see below |

There is no promise of support: this was made to get one printer working.

## Install

You need Apple's Command Line Tools (`xcode-select --install`). Connect the printer by USB,
switch it on, then:

```bash
git clone https://github.com/57ashraf/samsung-m2026-macos.git
cd samsung-m2026-macos
./install.sh
```

It builds the driver on your Mac, asks for your password to install it, and adds the printer.
The driver's files go only in `/Library/Printers`.

| Command | What it does |
|---|---|
| `./install.sh --add-printer` | Adds the printer later, once it is connected |
| `./install.sh --test-page` | Prints an A4 test page; it should look like `test-page-preview.png` |
| `sudo /Library/Printers/M2026/uninstall.sh` | Removes everything |
| `./build.sh` | Builds it again after a change |
| `/usr/bin/python3 tests/run.py` | Tests without a printer or installation |
| `/usr/bin/python3 tests/print_system.py` | Tests the installed driver through the print system |
| `/usr/bin/python3 tests/menu_bar.py` | Tests the menu bar icon without clicking or paper, after `./menu-bar.sh build` |
| `/usr/bin/python3 tests/phone_printing.py` | Tests phone printing without a phone or a printer |

If the printer disappears after a macOS update, run `./install.sh` again.

## Print from a phone or tablet

```bash
./phone-printing.sh on
```

The printer then shows up as "Samsung M2026 (Mac)" when you print from a phone on the same Wi-Fi. The
phone prints to the Mac, and the Mac prints as usual. It is off until you turn it on; `off` stops it
again and `status` tells you which it is. After `off`, two small files stay: a certificate in `~/.cups`
and a note of which network is home.

- **Turn it on at home the first time.** The network you are on then counts as your home network. On any
  other network it pauses by itself, and it carries on when you are back. `./phone-printing.sh home`
  makes the network you are on now your home network, for example after you get a new router.
- **Anyone on your home network can print while it is on.**
- It knows your home by the hardware address of the router, which stays on your Mac. macOS would only
  give the name of the Wi-Fi in return for access to your location.
- The Mac has to be awake, logged in and connected to the printer.
- One-sided only, because two-sided needs someone to put the paper back in.
- Made for iPhones and iPads. Android's built-in printing may find it too: the Mac accepts the page
  images (PWG Raster) and PDFs that Android uses.

## Menu bar icon

```bash
./menu-bar.sh install
```

Puts a printer icon at the top right of the screen, so you do not need Terminal. It switches phone
printing, prints a test page, opens the print queue, and shows whether the printer is connected and how
much toner is left. The icon is filled in while phones can print. It goes in your own Applications folder
and needs no password; `./menu-bar.sh remove` deletes it.

"Keep Mac awake while plugged in" starts ticked: a sleeping Mac cannot be found by phones. It only does
something while phones can print and the charger is connected.

The toner level is the printer's own estimate. The app asks for it when you open the menu, never in the
background. The printer cannot answer while it prints; the menu then shows the last answer it got.

## Another printer or Mac

The driver underneath, SpliX, already describes many Samsung, Xerox, Dell, Lexmark and Toshiba
printers. [AGENTS.md](AGENTS.md) explains what to change for a different one, and what went wrong
along the way. It is written so that you can point an AI coding tool at this folder and say
"make this work with my printer".

## Limits

- 600 dpi only. 1200 dpi is left out until it can be checked on the printer.
- The toner level is only in the menu bar icon, not in System Settings.
- Two-sided printing is by hand. The back sides print first. Then put the whole stack back in the tray
  just as it came out, printed side down, without flipping or turning it, and the fronts print.
- Apple has deprecated this kind of driver, so a future macOS may stop supporting it.

## What is in here

- `vendor/splix/`: [SpliX](https://github.com/OpenPrinting/splix), unmodified. It does most of the work.
- `patches/`: the page header Samsung's Mac driver sends, and reading grey levels from macOS.
- `src/halftone.cpp`: turns grey levels into dots. The dots macOS makes itself print far too dark.
- `src/cache.cpp`: replaces SpliX's page cache, which could make long jobs wait forever.
- `ppd/m2026.drv`: paper sizes and print options.
- `menu-bar/main.swift`, `menu-bar.sh`: the menu bar icon.
- `phone-printing.sh`: turns AirPrint for phones on and off, using `ippeveprinter` from macOS.
- `phone/`: two helpers for that. One pauses it away from home, the other turns the page images that
  phones may send into PDFs, which macOS can print.

## Credits and licence

GPL-2.0 (see `LICENSE`), like SpliX, by Aurélien Croc and contributors. The M2026 page header and
paper table come from the notes in [trapped/wifi-printer](https://github.com/trapped/wifi-printer),
and so does how to ask the printer for its toner level.
[boredjar-com/splix-macos](https://github.com/boredjar-com/splix-macos) showed how to run SpliX on
macOS 27. The idea of using `ippeveprinter` for phones comes from
[apple-silicon-printer-drivers](https://github.com/theshiver/apple-silicon-printer-drivers); the script here
is our own.
