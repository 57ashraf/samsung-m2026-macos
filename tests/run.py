"""Offline tests: PDF -> Apple's cgpdftoraster -> build/rastertoqpdl -> decode.py.

No printer and no installation needed. Usage: /usr/bin/python3 tests/run.py [REPEATS]
REPEATS (default 5) is how often each long job runs, to catch timing problems.
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from decode import PAPER, decode          # noqa: E402
from make_pdf import make_pdf             # noqa: E402

BUILD = os.environ.get("BUILD") or os.path.join(os.path.dirname(HERE), "build")
FILTER = os.path.join(BUILD, "rastertoqpdl")
PPD = os.path.join(BUILD, "m2026.ppd")
TO_RASTER = "/usr/libexec/cups/filter/cgpdftoraster"
STUCK_AFTER = int(os.environ.get("STUCK_AFTER", 15))       # seconds; a normal run takes one or two
SIZES = {name: (w, h) for name, w, h, _ in PAPER.values()}


def dots_ppd(work):
    """The printer description, but asking macOS for ready-made dots instead of grey levels.

    The long jobs use it: they test the order and storage of pages, and grey pages are 8 times
    as large. print_system.py runs long jobs with grey levels.
    """
    with open(PPD) as f:
        text = f.read()
    text, changed = re.subn(r"cupsColorSpace 18/cupsColorOrder 0/cupsBitsPerColor 8",
                            "cupsColorSpace 3/cupsColorOrder 0/cupsBitsPerColor 1", text)
    assert changed == 1
    with open(f"{work}/dots.ppd", "w") as f:
        f.write(text)
    return f.name


def raster(work, name, pages, options, copies=1, dense=False, ppd=PPD):
    size = options.split("PageSize=")[1].split()[0]
    pdf, ras = f"{work}/{name}.pdf", f"{work}/{name}.ras"
    make_pdf(pdf, *SIZES[size], pages, dense)
    with open(ras, "wb") as out:
        subprocess.run([TO_RASTER, "1", "test", name, str(copies), options, pdf], stdout=out,
                       stderr=subprocess.DEVNULL, env={**os.environ, "PPD": ppd}, check=True, timeout=120)
    os.remove(pdf)
    return ras


def run_filter(work, ras, options, copies=1, delay=0.0, tmpdir=None):
    """Runs the filter; reading starts after `delay` seconds, like a printer that is busy."""
    with tempfile.TemporaryDirectory(dir=work) as own:
        proc = subprocess.Popen([FILTER, "1", "test", "title", str(copies), options, ras],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env={**os.environ, "PPD": PPD, "TMPDIR": tmpdir or own})
        log = []
        reader = threading.Thread(target=lambda: log.append(proc.stderr.read()))
        reader.start()
        killer = threading.Timer(STUCK_AFTER, proc.kill)
        killer.start()
        time.sleep(delay)
        job = proc.stdout.read()
        code = proc.wait()
        killer.cancel()
        reader.join()
        log = log[0].decode("utf-8", "replace")
        assert code == 0, f"filter ended with {code} (-9: stuck and stopped): {log[-300:]}"
        left = os.listdir(own)
        assert not left, f"temporary files left behind: {left}"
    return job, log


def errors(log):
    return [l for l in log.splitlines() if l.startswith(("ERROR", "CRIT"))]


def test_size(work, size):
    options = f"PageSize={size}"
    ras = raster(work, f"size-{size}", 1, options)
    job, log = run_filter(work, ras, options)
    os.remove(ras)
    _, pages = decode(job)          # checks header, band width, checksums and compression
    assert not errors(log), errors(log)
    assert [p.name for p in pages] == [size], [p.name for p in pages]
    assert pages[0].number() == 1, "page content is missing or out of place"
    return f"{pages[0].stride} bytes wide"


def test_copies(work):
    options = "PageSize=A6"
    ras = raster(work, "copies", 2, options, copies=3)
    job, _ = run_filter(work, ras, options, copies=3)
    _, pages = decode(job)
    sheets = sorted(n for p in pages for n in [p.number()] * p.copies)
    assert sheets == [1, 1, 1, 2, 2, 2], sheets
    return "3 copies of 2 pages = 6 sheets"


def test_grey(work, ppd):
    """Greys have the right amount of toner, and black text is the same as macOS draws it."""
    jobs = [run_filter(work, raster(work, f"grey-{i}", 1, "PageSize=A4", ppd=p), "PageSize=A4")[0]
            for i, p in enumerate((PPD, ppd))]
    grey, plain = (list(decode(j)[1][0].rows()) for j in jobs)
    text = slice(200, 1550)
    assert grey[text] == plain[text], "text differs from macOS's own"
    share = []
    for i in range(11):         # the boxes drawn by make_pdf.py, 400 dots inside each, 5 patterns high
        left, top = int((44 + i * (595 - 88) / 11 - 12.5) * 600 / 72) // 8 + 1, 1700
        block = b"".join(row[left:left + 45] for row in grey[top:top + 200])
        share.append(1 - sum(bin(b).count("1") for b in block) / (len(block) * 8))
    assert share[0] == 0 and share[10] == 1 and .44 < share[5] < .5, share
    assert all(b - a > .01 for a, b in zip(share, share[1:])), share
    return "dots for 0% to 100%: " + " ".join(f"{100 * s:.0f}" for s in share)


def expected_order(count, duplex, padded=False):
    """Page numbers in the order they should come out; 0 is a blank page."""
    if duplex == "None":
        return list(range(1, count + 1))
    if padded and count % 2 and count > 1:
        # macOS adds a blank back to the last sheet, except when there is only one page
        return [0 if n > count else n for n in expected_order(count + 1, duplex)]
    # By hand: the back sides first, last to first; then the front sides
    return list(range(count - count % 2, 0, -2)) + list(range(1, count + 1, 2))


def test_long(work, ras, count, duplex, repeats, padded=False):
    options = f"PageSize=A6 Duplex={duplex}"
    swapped, first = 0, None
    for i in range(repeats):
        job, log = run_filter(work, ras, options, delay=0 if i % 2 else 1.0)
        assert not errors(log), errors(log)[:3]
        swapped = max(swapped, log.count("swapped to disk"))
        # The PJL header has the date; compare the page data only
        body = job.split(b"QPDL\n", 1)[1]
        if first is None:
            first = body
            _, pages = decode(job, two_sided=duplex != "None")
            want = expected_order(count, duplex, padded)
            order = [p.number(upside_down=duplex == "DuplexNoTumble" and n % 2 == 0)
                     for p, n in zip(pages, want)]
            assert len(pages) == len(want), f"{len(pages)} pages came out of {len(want)}"
            assert order == want, f"page order {order}"
        else:
            assert body == first, f"run {i + 1} gave different output"
    # On a busy Mac, too few pages may pile up in a second. Then give it longer.
    for delay in (4.0, 12.0):
        if count > 33 and not swapped:
            job, log = run_filter(work, ras, options, delay=delay)
            assert not errors(log), errors(log)[:3]
            assert job.split(b"QPDL\n", 1)[1] == first, "a slower run gave different output"
            swapped = log.count("swapped to disk")
    assert count <= 33 or swapped, "the test never used temporary files"
    return f"{repeats} runs, up to {swapped} pages kept on disk"


def test_no_tmp(work, ras, count):
    """If temporary files are refused, the job must still come out whole."""
    job, _ = run_filter(work, ras, "PageSize=A6", delay=1.0, tmpdir="/var/empty")
    _, pages = decode(job)
    assert [p.number() for p in pages] == list(range(1, count + 1))
    return f"{count} pages, all kept in memory"


def test_cut_short(work, ras, duplex):
    """A job that breaks off in the middle of a page must end, not wait forever."""
    cut = f"{ras}-{duplex}-cut"
    with open(ras, "rb") as src, open(cut, "wb") as dst:
        dst.write(src.read(os.path.getsize(ras) * 6 // 10))
    job, _ = run_filter(work, cut, f"PageSize=A6 Duplex={duplex}")
    _, pages = decode(job, two_sided=duplex != "None")
    assert 20 <= len(pages) < 40, len(pages)
    return f"{len(pages)} of 40 pages, then a clean end"


def main():
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    failed = 0
    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(6) as pool:
        tests = [(f"paper {s}", pool.submit(test_size, work, s)) for s in SIZES]
        tests.append(("copies", pool.submit(test_copies, work)))
        dots = dots_ppd(work)
        tests.append(("greys and text", pool.submit(test_grey, work, dots)))
        counts = (1, 2, 31, 40, 65)
        rasters = {n: pool.submit(raster, work, f"long-{n}", n, "PageSize=A6", 1, True, dots) for n in counts}
        rasters = {n: r.result() for n, r in rasters.items()}
        for n in counts:
            for duplex in ("None", "DuplexNoTumble", "DuplexTumble"):
                tests.append((f"{n} pages, Duplex={duplex}",
                              pool.submit(test_long, work, rasters[n], n, duplex, repeats)))
        # The same with two-sided also set for Apple's step, which is what macOS really does
        padded = {(n, d): pool.submit(raster, work, f"padded-{n}-{d}", n, f"PageSize=A6 Duplex={d}", 1, True, dots)
                  for n in counts for d in ("DuplexNoTumble", "DuplexTumble")}
        for (n, duplex), ras in padded.items():
            tests.append((f"{n} pages as macOS sends them, Duplex={duplex}",
                          pool.submit(test_long, work, ras.result(), n, duplex, repeats, True)))
        tests.append(("no temporary files allowed", pool.submit(test_no_tmp, work, rasters[40], 40)))
        for duplex in ("None", "DuplexNoTumble"):
            tests.append((f"cut short, Duplex={duplex}", pool.submit(test_cut_short, work, rasters[40], duplex)))
        for name, future in tests:
            try:
                print(f"ok    {name}: {future.result()}")
            except Exception as error:
                failed += 1
                print(f"FAIL  {name}: {type(error).__name__}: {error}")
    print(f"\n{len(tests) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
