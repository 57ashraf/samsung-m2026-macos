"""Writes a test PDF: make_pdf.py OUT.pdf WIDTH HEIGHT PAGES [plain|dense]

Every page carries its number as text and as a row of 12 black/white squares, so the decoder
can tell which page it is looking at. "dense" adds noise, to make pages large.
"""
import random
import sys

CELL = 14          # points; squares of the page-number code
CODE_BITS = 12
MARGIN = 12.5      # the printer cannot print closer to the edge


def code_cells(width, height):
    """Centre of each code square, in points from the bottom left; most significant first."""
    left = width / 2 - CODE_BITS * CELL / 2
    return [(left + (i + .5) * CELL, height * .5) for i in range(CODE_BITS)]


def page_content(width, height, number, dense):
    o = ["0 g 0 G"]
    rect = lambda x, y, w, h: o.append(f"{x:.3f} {y:.3f} {w:.3f} {h:.3f} re f")
    line = lambda x1, y1, x2, y2: o.append(f"{x1:.3f} {y1:.3f} m {x2:.3f} {y2:.3f} l S")
    text = lambda x, y, size, s: o.append(f"BT /F1 {size} Tf {x:.2f} {y:.2f} Td ({s}) Tj ET")

    # Page number code
    for i, (x, y) in enumerate(code_cells(width, height)):
        if number >> (CODE_BITS - 1 - i) & 1:
            rect(x - CELL / 2, y - CELL / 2, CELL, CELL)
    text(width / 2 - 84, height * .5 + 14, 11, f"Page {number}")

    # Corner marks and millimetre rulers along the edges of the printable area
    o.append("0.6 w")
    m, mm = MARGIN + 1.5, 72 / 25.4
    for cx, sx in ((m, 1), (width - m, -1)):
        for cy, sy in ((m, 1), (height - m, -1)):
            line(cx, cy, cx + sx * 24, cy)
            line(cx, cy, cx, cy + sy * 24)
    for i in range(int((width - 2 * m) / mm) + 1):
        line(m + i * mm, m, m + i * mm, m + (9 if i % 10 == 0 else 6 if i % 5 == 0 else 3))
    for i in range(int((height - 2 * m) / mm) + 1):
        line(m, m + i * mm, m + (9 if i % 10 == 0 else 6 if i % 5 == 0 else 3), m + i * mm)

    if width > 500 and height > 700 and not dense:    # smaller paper has no room for these
        y = height - 60
        text(44, y, 20, "Samsung M2026 test page")
        text(44, y - 18, 10, f"Paper {width:g} x {height:g} pt. Ruler ticks are 1 mm; long ticks are 10 mm.")
        for i, size in enumerate((6, 8, 10, 12, 16)):
            text(44, y - 46 - i * 19, size, f"{size} pt: The quick brown fox jumps over the lazy dog 0123456789")
        # Grey ramp, 0% to 100% black
        step = (width - 88) / 11
        for i in range(11):
            o.append(f"{1 - i / 10:.2f} g")
            rect(44 + i * step, y - 190, step, 40)
            o.append("0 g")
            text(44 + i * step + 3, y - 202, 8, f"{i * 10}%")
        # Smooth gradient
        for i in range(100):
            o.append(f"{1 - i / 99:.3f} g")
            rect(44 + i * (width - 88) / 100, y - 240, (width - 88) / 100 + .2, 26)
        o.append("0 g")
        # Fine lines, thin to thick, and a solid block
        for i in range(12):
            o.append(f"{.12 * (i + 1):.2f} w")
            line(44, height * .5 - 40 - i * 7, width / 2 - 10, height * .5 - 40 - i * 7)
        rect(width / 2 + 10, height * .5 - 120, width / 2 - 54, 82)
        # Circle: shows if horizontal and vertical scale differ
        o.append("1 w")
        cx, cy, r, k = width / 2, 110, 60, 33.137
        o.append(f"{cx + r} {cy} m {cx + r} {cy + k} {cx + k} {cy + r} {cx} {cy + r} c "
                 f"{cx - k} {cy + r} {cx - r} {cy + k} {cx - r} {cy} c "
                 f"{cx - r} {cy - k} {cx - k} {cy - r} {cx} {cy - r} c "
                 f"{cx + k} {cy - r} {cx + r} {cy - k} {cx + r} {cy} c S")
    if dense:
        rng = random.Random(number)
        for _ in range(2500):
            o.append(f"{rng.random():.2f} g")
            y = rng.uniform(30, height - 40)
            if abs(y - height * .5) < 40:
                continue
            rect(rng.uniform(30, width - 50), y, rng.uniform(2, 20), rng.uniform(2, 8))
    return "\n".join(o).encode()


def make_pdf(path, width, height, pages, dense=False):
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"",
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for n in range(1, pages + 1):
        data = page_content(width, height, n, dense)
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(data), data))
        objects.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %g %g]/Contents %d 0 R"
                       b"/Resources<</Font<</F1 3 0 R>>>>>>" % (width, height, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (pages, b" ".join(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    with open(path, "wb") as f:
        f.write(out)


if __name__ == "__main__":
    make_pdf(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4]),
             sys.argv[5:] == ["dense"])
