#!/usr/bin/env python3
"""Repack Newton screenshots (8-bit grayscale PNGs of a 16-gray screen) as
4-bit grayscale PNGs, compressed hard: about a tenth of the size.

    pngpack.py FILE.png ...
"""
import struct, sys, zlib


def read(path):
    d = open(path, 'rb').read()
    i, idat, hdr = 8, b'', None
    while i < len(d):
        n, = struct.unpack('>I', d[i:i + 4])
        t, c = d[i + 4:i + 8], d[i + 8:i + 8 + n]
        if t == b'IHDR':
            hdr = struct.unpack('>IIBBBBB', c)
        elif t == b'IDAT':
            idat += c
        i += 12 + n
    return hdr, zlib.decompress(idat)


def unfilter(raw, w, h, bpp=1):
    rows, prev, stride = [], bytearray(w * bpp), w * bpp
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b, c = prev[x], prev[x - bpp] if x >= bpp else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + b) & 255
            elif f == 3: line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line)); prev = line
    return rows


def pack(path):
    hdr, raw = read(path)
    w, h, depth, ctype = hdr[:4]
    if depth != 8 or ctype != 0:
        return False
    out = bytearray()
    for row in unfilter(raw, w, h):
        out.append(0)
        for x in range(0, w, 2):
            hi = (row[x] + 8) // 17
            lo = (row[x + 1] + 8) // 17 if x + 1 < w else 0
            out.append(hi << 4 | lo)

    def chunk(t, c):
        return struct.pack('>I', len(c)) + t + c + struct.pack('>I', zlib.crc32(t + c))
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 4, 0, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(bytes(out), 9)) + chunk(b'IEND', b''))
    open(path + '.tmp', 'wb').write(data)
    import os
    os.replace(path + '.tmp', path)
    return True


if __name__ == '__main__':
    for p in sys.argv[1:]:
        pack(p)
