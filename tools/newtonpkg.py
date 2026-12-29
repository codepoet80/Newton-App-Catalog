#!/usr/bin/env python3
"""Read Newton packages (per "Newton Formats 1.1"): the header, the part
directory, and the NewtonScript objects of frame parts, decoded to Python.

    pkg = Package(open('App.pkg', 'rb').read())
    pkg.name, pkg.version, pkg.parts[0].type, pkg.parts[0].root  # the part frame

Decoded values: int, str (strings), Symbol, Char, Binary, Array (a list with
a .cls), Frame (a dict), Magic (a magic pointer), NIL is None, TRUE is True.
"""
import datetime, struct

def u32(d, o): return struct.unpack_from('>I', d, o)[0]

class Symbol(str):
    def __repr__(self): return "'" + self

class Char(str):
    def __repr__(self): return '$' + self

class Magic(int):
    def __repr__(self): return '@%d' % self

class Binary:
    def __init__(self, cls, data): self.cls, self.data = cls, data
    def __repr__(self): return '<binary %r, %d bytes>' % (self.cls, len(self.data))

class Array(list):
    cls = None

class Frame(dict):
    pass

class Unresolved:
    """A reference that could not be decoded (dangling, or a cycle)."""
    def __init__(self, why): self.why = why
    def __repr__(self): return '<%s>' % self.why

EPOCH_1904 = datetime.datetime(1904, 1, 1)


def fix_text(t):
    """Old toolkits stored Mac Roman bytes as sign-extended 16-bit characters
    (0xA9, the copyright sign, became U+FFA9): map those back."""
    if any('\uff80' <= c <= '\uffff' for c in t):
        t = ''.join(bytes([ord(c) & 0xff]).decode('mac_roman') if '\uff80' <= c <= '\uffff' else c for c in t)
    return t

def mac_date(secs):
    if not secs: return None
    try: return EPOCH_1904 + datetime.timedelta(seconds=secs)
    except OverflowError: return None

# package and part flags
PKG_AUTO_REMOVE = 0x80000000
PKG_COPY_PROTECT = 0x40000000
PKG_NO_COMPRESSION = 0x10000000
PKG_RELOCATION = 0x04000000
PKG_FAST_COMPRESSION = 0x02000000
PKG_RELOCATION = 0x04000000
PART_PROTOCOL, PART_NOS, PART_RAW = 0, 1, 2
PART_AUTO_LOAD, PART_AUTO_REMOVE, PART_NOTIFY, PART_AUTO_COPY = 0x10, 0x20, 0x80, 0x100


class PackageError(Exception):
    pass


class Part:
    def __init__(self, pkg, index, offset, size, type_, flags, info):
        self.pkg, self.index = pkg, index
        self.offset, self.size, self.type, self.flags, self.info = offset, size, type_, flags, info
        self._root = None
        self._objs = None
        self._delta = 0

    @property
    def kind(self):
        return {PART_PROTOCOL: 'protocol', PART_NOS: 'frames', PART_RAW: 'raw'}.get(self.flags & 3, 'unknown')

    @property
    def root(self):
        """The part frame (frame parts only, uncompressed)."""
        if self._root is None and self.kind == 'frames':
            self._decode()
        return self._root

    def _decode(self):
        d = self.pkg.data
        start = self.pkg.partbase + self.offset
        end = start + self.size
        if end > len(d):
            raise PackageError('part %d extends past the end of the file' % self.index)
        # objects: the first one tells the alignment (4 for NOS 1, 8 for NOS 2)
        objs, o, align = {}, start, None
        while o + 12 <= end:
            w = u32(d, o)
            size, flags = w >> 8, w & 0xff
            if size < 12 or o + size > end:
                break
            if align is None:
                align = 4 if (u32(d, o + 4) & 1) else 8
            objs[o] = (size, flags)
            o += (size + align - 1) & ~(align - 1)
        self._objs = objs
        self._cache = {}
        if start not in objs:
            raise PackageError('part %d has no objects' % self.index)
        # References are offsets in the package, except in packages saved from
        # a Newton's memory, where they are addresses: find the difference.
        self._delta = 0
        first = u32(d, start + 12)
        if first & 3 == 1 and (first - 1) not in objs:
            self._delta = self._find_delta(first)
        # the first object is an array whose first slot is the part frame
        self._root = self.value(first)

    def coverage(self):
        """How much of the part the objects cover: about 1 for a whole part,
        less for one damaged in the archive."""
        if not self._objs:
            return 0.0
        start = self.pkg.partbase + self.offset
        last = max(self._objs)
        return min(1.0, (last + self._objs[last][0] - start) / float(self.size))

    def _find_delta(self, first):
        """The difference between references and offsets that lands the most
        references (slots of the first objects) on objects."""
        d = self.pkg.data
        refs = []
        for o in sorted(self._objs)[:300]:
            size, flags = self._objs[o]
            if flags & 1:  # slotted: array or frame
                for k in range(8, size, 4):
                    w = u32(d, o + k)
                    if w & 3 == 1:
                        refs.append(w - 1)
        best, best_hits = 0, 0
        for o in sorted(self._objs)[:64]:
            delta = (first - 1) - o
            hits = sum(1 for r in refs if (r - delta) in self._objs)
            if hits > best_hits:
                best, best_hits = delta, hits
        return best

    def value(self, r, depth=0):
        tag = r & 3
        if tag == 0:
            v = r >> 2
            return v - (1 << 30) if v & (1 << 29) else v
        if tag == 2:
            if r == 2: return None
            if r == 0x1a: return True
            if r & 0xf == 6: return Char(chr(r >> 4))
            if r == 0x55552: return Symbol('<symbol class>')
            if r == 0x32: return Symbol('<CodeBlock>')
            return Unresolved('immediate %#x' % r)
        if tag == 3:
            return Magic(r >> 2)
        a = r - 1 - self._delta
        if a in self._cache:
            return self._cache[a]
        if a not in self._objs:
            return Unresolved('dangling %#x' % r)
        if depth > 200:
            return Unresolved('too deep')
        d = self.pkg.data
        size, flags = self._objs[a]
        cls = u32(d, a + 8)
        if flags & 3 == 3:  # frame
            f = Frame()
            self._cache[a] = f
            tags = self._map_tags(cls - 1 - self._delta)
            for k in range((size - 12) // 4):
                tag_name = tags[k] if tags and k < len(tags) else 'slot%d' % k
                f[tag_name] = self.value(u32(d, a + 12 + 4 * k), depth + 1)
            return f
        if flags & 1:  # array
            arr = Array()
            self._cache[a] = arr
            arr.cls = self.value(cls, depth + 1) if cls != 2 else None
            for k in range((size - 12) // 4):
                arr.append(self.value(u32(d, a + 12 + 4 * k), depth + 1))
            return arr
        body = d[a + 12:a + size]
        if cls == 0x55552:  # symbol: hash, then the name
            v = Symbol(body[4:].split(b'\0')[0].decode('mac_roman'))
        else:
            c = self.value(cls, depth + 1)
            if isinstance(c, Symbol) and c.lower().startswith('string'):
                try:
                    v = fix_text(body.decode('utf-16-be').split('\0')[0])
                except UnicodeDecodeError:
                    v = Binary(c, body)
            else:
                v = Binary(c, body)
        self._cache[a] = v
        return v

    def _map_tags(self, a, depth=0):
        if a not in self._objs or depth > 30:
            return None
        d = self.pkg.data
        size, _ = self._objs[a]
        n = (size - 12) // 4
        sup = u32(d, a + 12)
        tags = []
        if sup & 3 == 1:
            tags = self._map_tags(sup - 1 - self._delta, depth + 1) or []
        for k in range(1, n):
            t = self.value(u32(d, a + 12 + 4 * k), depth + 1)
            tags.append(str(t))
        return tags


def unwrap(data):
    """The package inside data: as is, or after a MacBinary header."""
    if data[:7] == b'package':
        return data, None
    # MacBinary: a 128-byte header with the data fork length at 83
    if len(data) > 128 and data[0] == 0 and 0 < data[1] < 64 and data[128:135] == b'package':
        n = u32(data, 83)
        return data[128:128 + n], 'macbinary'
    return None, None


class Package:
    def __init__(self, data):
        d, self.wrapper = unwrap(data)
        if d is None or len(d) < 52:
            raise PackageError('not a Newton package')
        self.data = d
        self.signature = d[:8].decode('latin-1')
        self.type = d[8:12].decode('latin-1')
        (self.flags, self.version, co, cl, no, nl, self.size, ctime, mtime,
         _reserved, self.dirsize, nparts) = struct.unpack_from('>IIHHHHIIIIII', d, 12)
        if nparts > 1024 or 52 + 32 * nparts > len(d):
            raise PackageError('bad part count %d' % nparts)
        self.created, self.modified = mac_date(ctime), mac_date(mtime)
        base = 52 + 32 * nparts
        def info_string(off, length):
            raw = d[base + off:base + off + length]
            return fix_text(raw.decode('utf-16-be', 'replace').rstrip('\0'))
        self.copyright = info_string(co, cl)
        self.name = info_string(no, nl)
        self.parts = []
        for i in range(nparts):
            o = 52 + 32 * i
            off, sz, _sz2, typ, _r, fl, io, il, _cpo, _cpl = struct.unpack_from('>III4sIIHHHH', d, o)
            info = d[base + io:base + io + il].decode('mac_roman', 'replace').rstrip('\0')
            self.parts.append(Part(self, i, off, sz, typ.decode('latin-1'), fl, info))
        # packages with native code have relocation data between the directory
        # and the parts: {reserved, size, page size, entries, base address, ...}
        self.partbase = self.dirsize
        self.relocation = 0
        if self.flags & PKG_RELOCATION and len(d) >= self.dirsize + 8:
            self.relocation = struct.unpack_from('>I', d, self.dirsize + 4)[0]
            if self.dirsize + self.relocation <= len(d):
                self.partbase += self.relocation

    @property
    def nos2(self):
        """package1 packages need Newton 2.0 or later."""
        return self.signature == 'package1'
