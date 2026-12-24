"""Reads a print job made for the M2026 and checks it: decode.py JOB.qpdl [PNG_PREFIX]

Written from the published format notes, not from SpliX's code, so that a mistake in one is
not repeated in the other. Paper table and page header: github.com/trapped/wifi-printer
(docs/protocol.md, driver/paper.csv), which compared them with Samsung's own Mac driver.
"""
import re
import struct
import sys
import zlib

UEL = b"\x1b%-12345X"
MARGIN = 12.5
# code: (name, width pt, height pt, bytes per line at 600 dpi)
PAPER = {
    0: ("Letter", 612, 792, 640), 1: ("Legal", 612, 1008, 640), 2: ("A4", 595, 842, 608),
    3: ("Executive", 522, 756, 544), 6: ("Env10", 297, 684, 288), 7: ("Monarch", 279, 540, 288),
    8: ("C5", 459, 649, 480), 9: ("DL", 312, 624, 320), 11: ("B5", 516, 729, 544),
    12: ("EnvISOB5", 499, 709, 512), 16: ("A5", 420, 595, 416), 17: ("A6", 297, 420, 288),
    23: ("C6", 323, 459, 320), 24: ("Folio", 612, 936, 640), 28: ("Oficio", 612, 972, 640),
}


class BadJob(Exception):
    pass


def need(ok, message):
    if not ok:
        raise BadJob(message)


def expand(data, size):
    """Undoes compression type 0x11. `data` starts at the signature, without the checksum."""
    signature, literal = struct.unpack_from("<II", data)
    need(signature == 0x09ABCDEF, f"bad band signature {signature:#x}")
    need(0 < literal <= 128, f"bad literal prefix {literal}")
    distances = struct.unpack_from("<64H", data, 8)
    pos = 136 + literal
    out = bytearray(data[136:pos])
    while pos < len(data):
        tag = data[pos]
        if tag < 0x80:
            need(pos + 2 + tag <= len(data), "literal run past the end of the band")
            out += data[pos + 1:pos + 2 + tag]
            pos += 2 + tag
        else:
            need(pos + 1 < len(data), "copy run cut short")
            low = data[pos + 1]
            count = (tag & 0x7F) + ((low & 0xC0) << 1) + 3
            distance = distances[low & 0x3F]
            need(0 < distance <= len(out), f"copy distance {distance} outside the band")
            start = len(out) - distance
            chunk = bytes(out[start:start + count])
            while len(chunk) < count:
                chunk += chunk[:count - len(chunk)]
            out += chunk
            pos += 2
        need(len(out) <= size, "band expands past its size")
    need(len(out) == size, f"band expands to {len(out)} bytes, expected {size}")
    return bytes(out)


class Page:
    def __init__(self, header, bands):
        self.header, self.bands = header, bands
        self.name, self.width, self.height, self.stride = PAPER[header[4]]
        self.copies = int.from_bytes(header[2:4], "big")

    def dark(self, x_pt, y_pt):
        """Is the dot at this position (points from the bottom left of the paper) black?"""
        x = round((x_pt - MARGIN) * 600 / 72)
        y = round((self.height - MARGIN - y_pt) * 600 / 72)
        band = self.bands.get(y // 128)
        return bool(band) and not band[(x >> 3) * 128 + y % 128] >> (7 - (x & 7)) & 1

    def number(self, upside_down=False):
        """Page number from the squares drawn by make_pdf.py."""
        from make_pdf import code_cells
        value = 0
        for x, y in code_cells(self.width, self.height):
            if upside_down:
                x, y = self.width - x, self.height - y
            value = value << 1 | self.dark(x, y)
        return value

    def rows(self):
        """All printable rows, 1 bit per dot, 1 = white."""
        total = int((self.height - 2 * MARGIN) * 600 / 72)
        white = b"\xff" * self.stride
        for y in range(total):
            band = self.bands.get(y // 128)
            yield band[y % 128::128] if band else white

    def save_png(self, path):
        raw = b"".join(b"\0" + r for r in self.rows())
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", self.stride * 8,
                                                 len(raw) // (self.stride + 1), 1, 0, 0, 0, 0))
                    + chunk(b"pHYs", struct.pack(">IIB", 23622, 23622, 1))
                    + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def decode(job, two_sided=False):
    """Returns (PJL lines, pages). Raises BadJob at the first thing that is wrong."""
    need(job.startswith(UEL + b"@PJL"), "does not start with the PJL header")
    match = re.search(rb"@PJL ENTER LANGUAGE ?= ?QPDL\r?\n", job)
    need(match, "never switches to QPDL")
    pjl = [l.strip().decode("utf-8", "replace") for l in job[len(UEL):match.end()].splitlines()]
    pos, pages = match.end(), []
    while job[pos:pos + 1] == b"\0":
        h = job[pos:pos + 17]
        need(len(h) == 17 and h[4] in PAPER, "bad page header")
        _, width, height, stride = PAPER[h[4]]
        if not two_sided:
            size = [(v * 300 + 36) // 72 for v in (width, height)]
            expected = struct.pack(">BB2sBHHBBBBBBBB", 0, 6, h[2:4], h[4], *size,
                                   h[9], 0, 0, 0, 0, 3, 1, 6)
            need(h == expected, f"page header {h.hex()} should be {expected.hex()}")
            need(h[9] in (1, 2), f"bad paper source {h[9]}")
        pos += 17
        bands, last = {}, -1
        while job[pos:pos + 1] == b"\x0c":
            need(pos + 11 <= len(job), "band header cut short")
            _, index, dots, lines, kind, length = struct.unpack_from(">BBHHBI", job, pos)
            need(kind == 0x11, f"compression type {kind:#x}, expected 0x11")
            need(lines == 128, f"band height {lines}")
            need(dots == stride * 8, f"band is {dots / 8:g} bytes wide, expected {stride}")
            need(index > last, "bands out of order")
            body = job[pos + 11:pos + 11 + length]
            need(len(body) == length, "band cut short")
            need(sum(body[:-4]) & 0xFFFFFFFF == int.from_bytes(body[-4:], "big"), "bad checksum")
            bands[index] = expand(body[:-4], stride * 128)
            last, pos = index, pos + 11 + length
        need(last * 128 < (height - 2 * MARGIN) * 600 / 72, "band below the bottom of the page")
        need(job[pos:pos + 3] == b"\x01" + h[2:4], "bad page footer")
        pos += 3
        pages.append(Page(h, bands))
    need(job[pos:] == b"\t" + UEL, f"unexpected data at the end: {job[pos:pos + 20]!r}")
    return pjl, pages


if __name__ == "__main__":
    pjl, pages = decode(open(sys.argv[1], "rb").read())
    print("\n".join(pjl))
    for i, page in enumerate(pages, 1):
        print(f"page {i}: {page.name}, {len(page.bands)} bands, {page.copies} copy, header {page.header.hex()}")
        if len(sys.argv) > 2:
            page.save_png(f"{sys.argv[2]}-{i}.png")
