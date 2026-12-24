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
Files go only in `/Library/Printers`.

| Command | What it does |
|---|---|
| `./install.sh --add-printer` | Adds the printer later, once it is connected |
| `./install.sh --test-page` | Prints an A4 test page; it should look like `test-page-preview.png` |
| `sudo /Library/Printers/M2026/uninstall.sh` | Removes everything |
| `./build.sh` | Builds it again after a change |
| `/usr/bin/python3 tests/run.py` | Tests without a printer or installation |
| `/usr/bin/python3 tests/print_system.py` | Tests the installed driver through the print system |

If the printer disappears after a macOS update, run `./install.sh` again.

## Another printer or Mac

The driver underneath, SpliX, already describes many Samsung, Xerox, Dell, Lexmark and Toshiba
printers. [AGENTS.md](AGENTS.md) explains what to change for a different one, and what went wrong
along the way. It is written so that you can point an AI coding tool at this folder and say
"make this work with my printer".

## Limits

- 600 dpi only. 1200 dpi is left out until it can be checked on the printer.
- No toner level in System Settings.
- Two-sided printing is by hand. The back sides print first. Then put the whole stack back in the tray
  just as it came out, printed side down, without flipping or turning it, and the fronts print.
- Apple has deprecated this kind of driver, so a future macOS may stop supporting it.

## What is in here

- `vendor/splix/`: [SpliX](https://github.com/OpenPrinting/splix), unmodified. It does most of the work.
- `patches/`: the page header Samsung's Mac driver sends, and reading grey levels from macOS.
- `src/halftone.cpp`: turns grey levels into dots. The dots macOS makes itself print far too dark.
- `src/cache.cpp`: replaces SpliX's page cache, which could make long jobs wait forever.
- `ppd/m2026.drv`: paper sizes and print options.

## Credits and licence

GPL-2.0 (see `LICENSE`), like SpliX, by Aurélien Croc and contributors. The M2026 page header and
paper table come from the notes in [trapped/wifi-printer](https://github.com/trapped/wifi-printer).
[boredjar-com/splix-macos](https://github.com/boredjar-com/splix-macos) showed how to run SpliX on
macOS 27.
