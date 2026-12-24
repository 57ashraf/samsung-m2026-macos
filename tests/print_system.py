"""Prints through macOS's own print system to a stand-in printer on this Mac.

Needs the installed driver, no printer. Creates the print queue M2026_selftest, pointed at a
listener on 127.0.0.1, sends jobs with `lp`, checks what comes out, and removes the queue.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decode import decode           # noqa: E402
from make_pdf import make_pdf       # noqa: E402

QUEUE = "M2026_selftest"
PPD = "/Library/Printers/PPDs/Contents/Resources/SamsungM2026.ppd"


def listen(server, jobs, slow):
    while True:
        try:
            conn, _ = server.accept()
        except OSError:
            return
        data = bytearray()
        if slow.is_set():
            time.sleep(4)           # let finished pages pile up, as with a real printer
        with conn:
            while chunk := conn.recv(65536):
                data += chunk
        jobs.append(bytes(data))


def main():
    server = socket.create_server(("127.0.0.1", 0))
    jobs, slow = [], threading.Event()
    threading.Thread(target=listen, args=(server, jobs, slow), daemon=True).start()
    run = lambda *c: subprocess.run(c, check=True, capture_output=True, text=True)
    failed = 0
    run("lpadmin", "-p", QUEUE, "-E", "-v", f"socket://127.0.0.1:{server.getsockname()[1]}",
        "-P", PPD, "-o", "printer-is-shared=false", "-o", "printer-error-policy=abort-job")
    try:
        with tempfile.TemporaryDirectory() as work:
            for name, size, (w, h), pages, dense, options in (
                    ("one A4 page, default settings", "A4", (595, 842), 1, False, []),
                    ("Letter, manual feed", "Letter", (612, 792), 1, False,
                     ["-o", "PageSize=Letter", "-o", "InputSlot=Manual"]),
                    ("60 pages, slow printer", "A6", (297, 420), 60, True, ["-o", "PageSize=A6"]),
                    ("35 pages, two-sided by hand", "A6", (297, 420), 35, True,
                     ["-o", "PageSize=A6", "-o", "Duplex=DuplexNoTumble"])):
                pdf = f"{work}/job.pdf"
                make_pdf(pdf, w, h, pages, dense)
                before = len(jobs)
                slow.set() if dense else slow.clear()
                run("lp", "-d", QUEUE, *options, pdf)
                deadline = time.time() + 45
                while len(jobs) == before and time.time() < deadline:
                    time.sleep(.2)
                try:
                    assert len(jobs) > before, "nothing arrived"
                    two_sided = "Duplex=DuplexNoTumble" in options
                    _, out = decode(jobs[-1], two_sided)
                    # Two-sided: back sides first, last to first. For an odd number of pages,
                    # macOS adds a blank back (0) to the last sheet.
                    sheets = (pages + 1) // 2
                    order = [p.number(upside_down=two_sided and i < sheets) for i, p in enumerate(out)]
                    want = ([0 if n > pages else n for n in range(2 * sheets, 0, -2)]
                            + list(range(1, pages + 1, 2))
                            if two_sided else list(range(1, pages + 1)))
                    assert {p.name for p in out} == {size}, {p.name for p in out}
                    assert order == want, f"pages {order}"
                    assert out[0].header[9] == (2 if "InputSlot=Manual" in options else 1), "paper source"
                    print(f"ok    {name}: {len(out)} pages, {len(jobs[-1])} bytes")
                except Exception as error:
                    failed += 1
                    print(f"FAIL  {name}: {type(error).__name__}: {error}")
                    print(subprocess.run(["lpstat", "-l", "-p", QUEUE], capture_output=True, text=True).stdout)
    finally:
        subprocess.run(["cancel", "-a", "-x", QUEUE], capture_output=True)
        run("lpadmin", "-x", QUEUE)
        server.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
