"""Tests phone-printing.sh without a phone, a printer or the network, and without turning it on.

Needs the installed driver. Sends AirPrint jobs to ippeveprinter on this Mac only (not announced),
which hands them to phone-printing.sh, which prints to a temporary queue and stand-in printer.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from decode import decode                                # noqa: E402
from make_pdf import make_pdf                            # noqa: E402
from print_system import PPD, QUEUE, listen              # noqa: E402

SCRIPT = os.path.join(os.path.dirname(HERE), "phone-printing.sh")
JOB = """{ OPERATION Print-Job GROUP operation-attributes-tag
 ATTR charset attributes-charset utf-8  ATTR naturalLanguage attributes-natural-language en
 ATTR uri printer-uri $uri  ATTR mimeMediaType document-format %s
 GROUP job-attributes-tag %s
 FILE $filename  STATUS successful-ok }"""


ASK = """{ OPERATION Get-Printer-Attributes GROUP operation-attributes-tag
 ATTR charset attributes-charset utf-8  ATTR naturalLanguage attributes-natural-language en
 ATTR uri printer-uri $uri  STATUS successful-ok  DISPLAY document-format-supported }"""


def colour_page(width=2480, height=3508):
    """An A4 page in Apple Raster, in colour at 300 dpi: white with a red band. macOS only makes grey ones."""
    def runs(pixel, count):
        return b"".join(bytes([min(128, count - i) - 1]) + pixel for i in range(0, count, 128))

    def lines(line, count):
        return b"".join(bytes([min(256, count - i) - 1]) + line for i in range(0, count, 256))

    white, red = b"\xff\xff\xff", b"\xc0\x20\x20"
    empty = runs(white, width)
    band = runs(white, 400) + runs(red, width - 800) + runs(white, 400)
    number = lambda n: n.to_bytes(4, "big")
    return (b"UNIRAST\0" + number(1) + bytes([24, 1, 1, 4]) + bytes(8) + number(width) + number(height)
            + number(300) + bytes(8) + lines(empty, 1000) + lines(band, 300) + lines(empty, height - 1300))


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def main():
    server, jobs, failed = socket.create_server(("127.0.0.1", 0)), [], 0
    threading.Thread(target=listen, args=(server, jobs, threading.Event()), daemon=True).start()
    run = lambda *c, **k: subprocess.run(c, check=True, capture_output=True, text=True, **k)
    run("lpadmin", "-p", QUEUE, "-E", "-v", f"socket://127.0.0.1:{server.getsockname()[1]}",
        "-P", PPD, "-o", "printer-is-shared=false", "-o", "printer-error-policy=abort-job")
    airprint = None
    try:
        with tempfile.TemporaryDirectory(suffix=" with space") as work:
            path = lambda name: os.path.join(work, name)
            port = free_port()
            env = {**os.environ, "M2026_QUEUE": QUEUE, "M2026_LOG": path("log"), "M2026_SPOOL": path("spool"),
                   "M2026_SUPPORT": path("support"), "M2026_PORT": str(port), "M2026_ANNOUNCE": "off",
                   "M2026_NETWORKS": path("networks"), "M2026_LABEL": "local.samsung-m2026.test"}

            def connect_to(*routers):              # pretends that the Mac is on these networks
                with open(path("new"), "w") as f:
                    f.write("\n".join(routers))
                os.replace(path("new"), path("networks"))

            connect_to("home-router")
            airprint = subprocess.Popen([SCRIPT, "run"], env=env, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
            for _ in range(100):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(.1)
            # This Mac's address on the network, as a phone would use it. Nothing is sent here.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                try:
                    s.connect(("192.0.2.1", 9))
                    host = s.getsockname()[0]
                except OSError:
                    host = "localhost"

            make_pdf(path("a4.pdf"), 595, 842, 2)
            make_pdf(path("a5.pdf"), 420, 595, 1)
            make_pdf(path("letter.pdf"), 612, 792, 1)
            run("sips", "-s", "format", "jpeg", os.path.join(HERE, "..", "test-page-preview.png"),
                "--out", path("photo.jpg"))
            # Page images, as macOS itself makes them for AirPrint and Mopria printers
            for name, kind in (("a4.urf", "image/urf"), ("a4.pwg", "image/pwg-raster")):
                with open(path(name), "wb") as f:
                    subprocess.run(["cupsfilter", "-p", path("support/phone.ppd"), "-m", kind, path("a4.pdf")],
                                   check=True, stdout=f, stderr=subprocess.DEVNULL)
            with open(path("colour.urf"), "wb") as f:
                f.write(colour_page())
            media_col = "ATTR collection media-col { MEMBER collection media-size { " \
                        "MEMBER integer x-dimension 21590 MEMBER integer y-dimension 27940 } }"
            # ipps is the encrypted connection that iPhones insist on
            tests = (
                    ("ipp", "not encrypted", "a5.pdf", "application/pdf", "ATTR keyword media iso_a5_148x210mm", "A5", 1),
                    ("ipps", "two pages, no size given", "a4.pdf", "application/pdf", "", "A4", 2),
                    ("ipps", "A5 by name", "a5.pdf", "application/pdf", "ATTR keyword media iso_a5_148x210mm", "A5", 1),
                    ("ipps", "Letter by measurements", "letter.pdf", "application/pdf", media_col, "Letter", 1),
                    ("ipps", "photo", "photo.jpg", "image/jpeg", "ATTR keyword media iso_a4_210x297mm", "A4", 1),
                    ("ipps", "page images from an iPhone (URF)", "a4.urf", "image/urf", "", "A4", 2),
                    ("ipps", "page images in colour", "colour.urf", "image/urf", "", "A4", 1),
                    ("ipps", "page images from Android (PWG)", "a4.pwg", "image/pwg-raster", "", "A4", 2),
                    ("ipps", "kind of file not given", "a4.urf", "application/octet-stream", "", "A4", 2),
                    ("ipps", "three copies", "a4.pdf", "application/pdf", "ATTR integer copies 3", "A4", 6))
            with open(path("ask.test"), "w") as f:
                f.write(ASK)
            answer = run("ipptool", "-t", f"ipps://{host}:{port}/ipp/print", path("ask.test")).stdout
            offered = set(answer.split("document-format-supported (1setOf mimeMediaType) = ")[1].split()[0].split(","))
            # PostScript is offered as well, see phone-printing.sh. Phones do not use it.
            good = offered - {"application/postscript"} == {test[3] for test in tests}
            failed += not good
            print("ok    every kind of file offered to phones is tested here" if good else f"FAIL  offered: {offered}")

            for scheme, name, file, kind, attributes, size, sheets in tests:
                with open(path("job.test"), "w") as f:
                    f.write(JOB % (kind, attributes))
                before = len(jobs)
                try:
                    sent = subprocess.run(["ipptool", "-tf", path(file), f"{scheme}://{host}:{port}/ipp/print",
                                           path("job.test")], capture_output=True, text=True)
                    assert sent.returncode == 0, sent.stdout[-400:]
                    deadline = time.time() + 20
                    while len(jobs) == before and time.time() < deadline:
                        time.sleep(.1)
                    assert len(jobs) > before, "nothing arrived; log: " + open(path("log")).read()
                    _, pages = decode(jobs[-1])
                    assert {p.name for p in pages} == {size}, {p.name for p in pages}
                    out = sum(int.from_bytes(p.header[2:4], "big") for p in pages)
                    assert out == sheets, f"{out} sheets instead of {sheets}"
                    assert all(any(p.bands.values()) for p in pages), "blank page"
                    print(f"ok    {name}: {out} sheet(s) of {size}")
                except Exception as error:
                    failed += 1
                    print(f"FAIL  {name}: {type(error).__name__}: {error}")

            # Straight to the script: what it must not pass on
            before = len(jobs)
            with open(path("a4.urf"), "rb") as whole, open(path("short.urf"), "wb") as f:
                f.write(whole.read()[:-5000])
            for name, extra, works in (
                    ("unknown kind of file is refused", {"CONTENT_TYPE": "application/postscript"}, False),
                    ("a PDF that claims to be a page image is refused", {"CONTENT_TYPE": "image/urf"}, False),
                    ("a page image that was cut short is refused", {"CONTENT_TYPE": "image/urf", "FILE": "short.urf"}, False),
                    ("raw printer data is refused", {"CONTENT_TYPE": "application/octet-stream"}, False),
                    ("options hidden in the paper size are dropped",
                     {"CONTENT_TYPE": "application/pdf", "IPP_MEDIA": "A4 raw job-sheets=secret", "IPP_COPIES": "9999"}, True)):
                done = subprocess.run([path("support/phone-printing.sh"), path(extra.pop("FILE", "a4.pdf"))], env={**env, **extra}, capture_output=True, text=True)
                good = (done.returncode == 0) == works
                if works and good:
                    deadline = time.time() + 20
                    while len(jobs) == before and time.time() < deadline:
                        time.sleep(.1)
                    good = len(jobs) == before + 1 and len(decode(jobs[-1])[1]) == 2
                failed += not good
                print(("ok    " if good else "FAIL  ") + name)

            def answers():
                with socket.socket() as s:
                    s.settimeout(2)
                    return s.connect_ex((host, port)) == 0

            for name, routers, works in (
                    ("on another network", ["cafe-router"], False),
                    ("back home", ["home-router"], True),
                    ("at home and on another network", ["home-router", "cafe-router"], False),
                    ("back home again", ["home-router"], True),
                    ("no network", [], False)):
                connect_to(*routers)
                deadline = time.time() + 10
                while answers() != works and time.time() < deadline:
                    time.sleep(.2)
                time.sleep(1.5)                    # and it stays that way
                good = answers() == works
                failed += not good
                print(("ok    " if good else "FAIL  ") + f"{name}: phones can{'' if works else 'not'} print")
            refused = subprocess.run([SCRIPT, "home"], env=env, capture_output=True, text=True)
            connect_to("new-router")
            before = answers()
            run(SCRIPT, "home", env=env)
            deadline = time.time() + 10
            while not answers() and time.time() < deadline:
                time.sleep(.2)
            good = refused.returncode != 0 and not before and answers()
            failed += not good
            print(("ok    " if good else "FAIL  ") + "another network can be made home, but not without a network")

            left = os.listdir(path("spool"))
            failed += bool(left)
            print(f"FAIL  documents left behind: {left}" if left else "ok    no documents left behind")
    finally:
        if airprint:
            airprint.terminate()                   # it stops ippeveprinter as well
            airprint.wait(10)
        subprocess.run(["cancel", "-a", "-x", QUEUE], capture_output=True)
        run("lpadmin", "-x", QUEUE)
        server.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
