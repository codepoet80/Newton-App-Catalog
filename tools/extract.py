#!/usr/bin/env python3
"""Build the catalog from a mirror of UNNA.

    extract.py [MIRROR_FILES_DIR OUT_DIR [WORK_DIR]] [--also DIR] [--fresh]

A folder whose files have not changed since the last run is not read again:
what it held is kept in WORK_DIR/scan.pickle (see ScanCache). --fresh reads
everything.

Every app folder of the archive becomes one entry (its subfolders included;
books are one entry per title, loose files in a category one per package). Packages are found by
their contents (any name, MacBinary-wrapped, or inside .hqx/.sit/.sea/.zip/...
archives, which are unpacked with `unar`). Writes OUT_DIR/catalog.json,
OUT_DIR/entries/<entry id>.json (all of an entry: documents in full, images,
every file), OUT_DIR/icons/<entry id>.png, OUT_DIR/media/ (images, TIFF and
PICT made PNG), and, for Azure, every package found, unpacked, under
OUT_DIR/packages/ (so people need no StuffIt to get at them) and the PDFs
under OUT_DIR/files/.
"""
import hashlib, json, os, pickle, re, shutil, subprocess, sys, zlib, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import documents
from newtonpkg import Package, PackageError, Frame, Binary, Array, Symbol, Magic, unwrap, \
    PKG_AUTO_REMOVE, PKG_COPY_PROTECT

ARCHIVES = ('.hqx', '.sit', '.sea', '.zip', '.cpt', '.bin', '.lha', '.lzh', '.gz', '.tgz', '.tar', '.pit', '.dd')
IMAGES = ('.gif', '.jpg', '.jpeg', '.png')
CONVERT_IMAGES = ('.tif', '.tiff', '.pict', '.pct', '.bmp')   # to PNG, with sips

# Screens, in portrait: MessagePad 100-130 240x320 (2.0 adds landscape),
# MessagePad 2000/2100 320x480, eMate 300 480x320 (landscape only).
SMALL_SCREEN = (250, 340)   # 240 x 336, with a margin: apps often reach a little past the edges
EMATE_HEIGHT = 330


def slug(path):
    s = re.sub(r'[^A-Za-z0-9]+', '-', path).strip('-').lower()
    return s[:120]


def work_name(path):
    """slug(), but never the same for two long paths that begin alike."""
    s = re.sub(r'[^A-Za-z0-9]+', '-', path).strip('-').lower()
    return s if len(s) <= 120 else s[:107] + '-' + hashlib.sha1(path.encode()).hexdigest()[:12]


def bitmap_rows(b):
    """FramBitmap: 16-byte header (baseAddr, rowBytes, bounds), then 1-bit rows."""
    d = b.data
    if len(d) < 16: return None
    rowbytes = struct.unpack_from('>h', d, 4)[0] & 0x3fff
    top, left, bottom, right = struct.unpack_from('>4h', d, 8)
    w, h = right - left, bottom - top
    if not (0 < w <= 256 and 0 < h <= 256 and rowbytes >= (w + 7) // 8 and len(d) >= 16 + rowbytes * h):
        return None
    return w, h, [[bool(d[16 + y * rowbytes + x // 8] & (0x80 >> (x % 8))) for x in range(w)] for y in range(h)]


def png(w, h, rgba_rows):
    raw = b''.join(b'\0' + bytes(row) for row in rgba_rows)
    def chunk(t, c):
        return struct.pack('>I', len(c)) + t + c + struct.pack('>I', zlib.crc32(t + c))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def icon_png(icon):
    """PNG bytes for an icon frame {bits, mask?, bounds}, or None."""
    if not isinstance(icon, Frame) or not isinstance(icon.get('bits'), Binary):
        return None
    bits = bitmap_rows(icon['bits'])
    if not bits: return None
    w, h, rows = bits
    mask = bitmap_rows(icon['mask']) if isinstance(icon.get('mask'), Binary) else None
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            black = rows[y][x]
            opaque = mask[2][y][x] if mask and y < mask[1] and x < mask[0] else black
            row += ([0, 0, 0, 255] if black else [255, 255, 255, 255 if opaque else 0])
        out.append(row)
    return png(w, h, out)


def grey_icon_png(icon):
    """PNG bytes for a Newton 2.1 icon that is only a 16-grey picture, or None.
    White reached from the edge is see-through."""
    if not isinstance(icon, Frame) or not isinstance(icon.get('data'), Binary): return None
    d = bytes(icon['data'].data)
    if len(d) < 28: return None
    row, top, left, bottom, right, flags = struct.unpack('>H2xhhhhI', d[4:20])
    w, h = right - left, bottom - top
    if flags & 0xff != 4 or not (0 < w <= 64 and 0 < h <= 64) or row * 2 < w or len(d) < 28 + row * h: return None
    px = [[d[28 + y * row + x // 2] >> (0 if x & 1 else 4) & 15 for x in range(w)] for y in range(h)]
    clear, todo = set(), [(x, y) for y in range(h) for x in range(w) if x in (0, w - 1) or y in (0, h - 1)]
    while todo:
        x, y = todo.pop()
        if (x, y) in clear or not (0 <= x < w and 0 <= y < h) or px[y][x]: continue
        clear.add((x, y)); todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return png(w, h, [[v for x in range(w) for v in [255 - 17 * px[y][x]] * 3 + [0 if (x, y) in clear else 255]] for y in range(h)])


# ---------------------------------------------------------------- packages

def rect(v):
    if isinstance(v, Frame) and all(isinstance(v.get(k), int) for k in ('left', 'top', 'right', 'bottom')):
        return v['right'] - v['left'], v['bottom'] - v['top']
    return None


def platform_of(info):
    m = re.search(r'platform file (.+?)(?: v\d+)?$', info or '')
    return m.group(1).strip() if m else None


def describe_package(path, data, source):
    pkg = Package(data)
    info = {
        'file': source,
        'sha1': hashlib.sha1(data).hexdigest(),
        'size': len(data),
        'name': pkg.name,
        'signature': pkg.signature,
        'version': pkg.version,
        'copyright': pkg.copyright or None,
        'created': pkg.created.strftime('%Y-%m-%d') if pkg.created else None,
        'autoRemove': bool(pkg.flags & PKG_AUTO_REMOVE),
        'copyProtected': bool(pkg.flags & PKG_COPY_PROTECT),
        'parts': [],
    }
    if pkg.wrapper: info['wrapper'] = pkg.wrapper
    icon = None
    for part in pkg.parts:
        p = {'type': part.type, 'kind': part.kind}
        if part.info: p['info'] = part.info
        plat = platform_of(part.info)
        if plat: p['platform'] = plat
        if part.kind == 'frames':
            try:
                root = part.root
            except Exception as e:
                root = None
                p['error'] = str(e)
                p['damaged'] = 'the file is cut short' if 'past the end' in str(e) else str(e)
            if root is not None:
                cov = part.coverage()
                if cov < 0.97:
                    p['damaged'] = 'only %d%% of the part can be read' % int(cov * 100)
            if isinstance(root, Frame):
                if isinstance(root.get('app'), str): p['app'] = str(root['app'])
                if isinstance(root.get('text'), str): p['title'] = root['text']
                form = root.get('theForm')
                if isinstance(form, Frame):
                    size = rect(form.get('viewBounds'))
                    if size: p['viewSize'] = size
                    if isinstance(form.get('viewJustify'), int): p['viewJustify'] = form['viewJustify']
                if 'iconPro' in root: p['iconPro'] = True
                book = root.get('book')
                if isinstance(book, Frame):
                    if isinstance(book.get('isbn'), str): p['isbn'] = book['isbn']
                    if isinstance(book.get('title'), str): p['title'] = book['title']
                    if isinstance(book.get('shortTitle'), str): p['shortTitle'] = book['shortTitle']
                    # the smallest page it has a layout for
                    pages = [rect(r.get('pageSize')) for r in (book.get('rendering') or []) if isinstance(r, Frame)]
                    pages = [x for x in pages if x]
                    if pages: p['viewSize'] = min(pages, key=lambda x: x[0] * x[1])
                    if icon is None and book.get('icon') is not None:
                        icon = icon_png(book.get('icon'))
                if icon is None and root.get('icon') is not None:
                    icon = icon_png(root.get('icon')) if not isinstance(root.get('icon'), Magic) else rom_icon(root['icon'])
                if icon is None: icon = grey_icon_png(root.get('icon'))
        info['parts'].append(p)
    damaged = [p['damaged'] for p in info['parts'] if p.get('damaged')]
    if damaged:
        info['damaged'] = damaged[0]
    return info, icon


HELPER = re.compile(r'remov|uninstal|unlock|delet|patch|regist|setup|installer|fix|update|cleaner|killer|\b(sas?|sai|cs|benz)[ -]?reg\b|diagnostic', re.I)
DOCS = re.compile(r'guide|manual|\bhelp\b|read ?me|\bdocs?\b|documentation|reference', re.I)


def pkg_label(pk):
    """A package's name without its signature: 'SA Reg:SAS' -> 'SA Reg'."""
    return re.sub(r':[^:]*$', '', pk['name'] or '').strip(' -')


ROLES = [   # (role, pattern on the package's name and part titles), first match wins
    ('registration', re.compile(r'regist|\b(sas?|sai|cs|benz)[ -]?reg\b|newtonid', re.I)),
    ('remover', re.compile(r'remov|uninstal|delet|killer|eraser', re.I)),
    ('unlocker', re.compile(r'unlock', re.I)),
    ('runtime', re.compile(r'runtime|\blib\b|library|\w+lib\b', re.I)),
    ('installer', re.compile(r'setup|installer|install\b', re.I)),
]


def package_role(pk, entry_kind, title_pkg, folder):
    """What a package is to its entry: main (the software itself), or a
    registration helper, remover, unlocker, runtime, installer, manual, font,
    sounds, or part (another piece of it: a plug-in, a module, an edition)."""
    if title_pkg is not None and pk is title_pkg:
        return 'main'
    labels = [pkg_label(pk)] + [p.get('title') or '' for p in pk['parts']]
    for role, pat in ROLES:
        if any(pat.search(t) for t in labels if t) and not pat.search(folder):
            return role
    types = {p['type'] for p in pk['parts']}
    if 'book' in types and entry_kind != 'book':
        return 'manual'
    if types == {'font'} and entry_kind != 'font':
        return 'font'
    if any(DOCS.search(t) for t in labels if t) and entry_kind != 'book':
        return 'manual'
    return 'part'


def holder(copyright):
    """'©1994-7 Stand Alone, Inc.' -> 'Stand Alone, Inc.'. A notice may name
    Apple (NTK's default) and then the developer: the developer wins."""
    c = copyright or ''
    if re.search(r'your copyright', c, re.I):
        return None
    names = []
    for seg in re.split(r'©|\(c\)|copyright', c, flags=re.I):
        if re.search(r'apple computer', seg, re.I):
            names.append('Apple Computer, Inc.')
            continue
        t = re.sub(r'(?i)all rights reserved\.?( worldwide)?|\(demo version\)|and his licensors', ' ', seg)
        t = re.sub(r'\b(19|20)\d\d(\s*[-,]\s*(19|20)?\d{1,2})*\b', ' ', t)
        t = re.sub(r'^\s*(\w+ is|is|by)\s+', ' ', t)
        t = ' '.join(t.split()).strip(' ,;&')
        t = re.sub(r'\.$', '', t) if not re.search(r'\b(Inc|Ltd|Corp|Co)\.$', t) else t
        if 2 < len(t) < 60 and re.search(r'[A-Za-z]{2}', t):
            names.append(t)
    own = [n for n in names if n != 'Apple Computer, Inc.']
    return own[0] if own else (names[0] if names else None)


# notices that development tools put in every package they make: they name
# the tool's maker, so they count only for the maker's own signatures
TOOL_NOTICES = {'Apple Computer, Inc.': {'PIEDTS', 'DTS', 'Newton', 'Apple'},
                'David Fedor': {'Paperback'}}
NO_DEVELOPER = {'SIG'}   # NTK's default signature: unrelated developers who kept it


def developers(entries):
    """Signature -> developer: the copyright holder most of its packages name.
    Apple's own signatures (DTS sample code) name Apple; others who left NTK's
    Apple notice in name themselves in most of their packages."""
    names = {}
    for e in entries:
        for pk in e['packages']:
            sigs = {p['app'].split(':', 1)[1] for p in pk['parts'] if ':' in (p.get('app') or '')}
            h = holder(pk.get('copyright'))
            for sig in sigs:
                if h:
                    names.setdefault(sig, {}).setdefault(h, 0)
                    names[sig][h] += 1
    out = {}
    for sig, counts in names.items():
        if sig in NO_DEVELOPER:
            continue
        own = {h: n for h, n in counts.items() if TOOL_NOTICES.get(h) is None or sig in TOOL_NOTICES[h]}
        best = max(own, key=own.get) if own else None
        # a name seen on under half its packages is a guess: show the signature
        out[sig] = best if best and own[best] * 2 >= sum(counts.values()) else sig
    return out


def main_packages(folder, pkgs):
    """The packages that are the software itself, not helpers that ship with
    it (registration, removers, unlockers...), unless the folder is the helper."""
    if HELPER.search(folder):
        return pkgs
    def helper(pk):
        labels = [pkg_label(pk)] + [p.get('title') or '' for p in pk['parts']]
        return any(HELPER.search(t) for t in labels if t)
    main = [pk for pk in pkgs if not helper(pk)]
    return main or pkgs


def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def choose_title(folder, pkgs):
    """(title, package): the main software's title and the package it is in.
    The part that matches the folder name best, not a helper (registration,
    remover...) nor a manual, and the biggest. Auto parts (extensions that
    load themselves) count only when named like the folder."""
    best, best_pk, best_score = None, None, None
    f = norm(re.sub(r'[\d._-]+(demo|beta|b\d*|a\d*)?$', '', folder, flags=re.I)) or norm(folder)
    for pk in main_packages(folder, pkgs):
        for p in pk['parts']:
            if p['type'] not in ('form', 'book', 'auto'):
                continue
            t = ' '.join(re.sub(r':[^:]*$', '', p.get('title') or pk['name'] or '').split()).strip(' -')
            if not t:
                continue
            n = norm(t)
            matches = bool(n and f and (n in f or f in n))
            if p['type'] == 'auto' and not matches:
                continue
            score = pk['size'] / 1e6
            if matches:
                score += 10
            if HELPER.search(t) and not HELPER.search(folder):
                score -= 20
            if DOCS.search(t) and not DOCS.search(folder):
                score -= 12
            if p['type'] == 'form':
                score += 3
            elif p['type'] == 'book':
                score += 2
            if best_score is None or score > best_score:
                best, best_pk, best_score = t, pk, score
    if best:
        return expand(best, folder, pkgs), best_pk
    return pretty_folder(strip_version(folder)), None


def is_abbreviation(short, long):
    """'NGP' of 'NewtonGraphicsPackage', 'BrigadierGerar' of 'Exploits Of
    Brigadier Gerard': the letters of short, in order, inside a longer long."""
    a, b = norm(short), norm(long)
    if not a or len(b) < len(a) + 3:
        return False
    it = iter(b)
    return all(c in it for c in a)


ARCHIVE_EXT = re.compile(r'(\.(sea|hqx|sit|zip|bin|cpt|gz|tar|tgz|lha|lzh|exe))+$', re.I)


def strip_version(name):
    name = ARCHIVE_EXT.sub('', name) or name
    return re.sub(r'([\s_-]*v?\d[\d.]*([ab]|fc|d)?\d*)+$', '', name, flags=re.I) or name


def expand(label, folder, pkgs):
    """The Extras label is short (often cut to fit under the icon): use the
    folder's or the file's name when the label is an abbreviation of it."""
    names = [pretty_folder(strip_version(folder))]
    if len(pkgs) == 1:
        f = os.path.splitext(pkgs[0]['file'].split('/')[-1])[0]
        names.append(pretty_folder(strip_version(re.sub(r'\(.*?\)', '', f))))
    for n in names:
        if is_abbreviation(label, n):
            return n
    return label


CURATED = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'curated.json')


_collections = None


def collections():
    global _collections
    if _collections is None:
        cur = json.load(open(CURATED)) if os.path.exists(CURATED) else {}
        _collections = set(cur.get('_collections', []))
    return _collections


def apply_curation(entries):
    """curated.json: hand corrections by entry id, kept in the repo and laid
    over what the packages say, e.g. {"applications-diner2-01s": {"title":
    "Diner", "description": "...", "compat": {"emate": false}}}. A dict merges
    into the entry's dict; anything else replaces the value. "roles" sets the
    role of single packages, by file: {"roles": {"Game2000.pkg": "alt"}}."""
    if not os.path.exists(CURATED):
        return
    cur = json.load(open(CURATED))
    by_id = {e['id']: e for e in entries}
    for eid, fix in cur.items():
        if eid.startswith('_'):   # settings, not an entry
            continue
        e = by_id.get(eid)
        if not e:
            print('curated.json: no entry %s' % eid, file=sys.stderr)
            continue
        for k, v in fix.items():
            if k == 'description':
                e['curatedDescription'] = v   # shown above the readme
            elif k == 'roles':
                for file, role in v.items():
                    found = [pk for pk in e['packages'] if pk['file'] == file]
                    if not found:
                        print('curated.json: %s has no package %s' % (eid, file), file=sys.stderr)
                    for pk in found:
                        pk['role'] = role
            elif isinstance(v, dict) and isinstance(e.get(k), dict):
                e[k].update(v)
            else:
                e[k] = v
        e['curated'] = sorted(fix)


def pretty_folder(folder):
    """'NewtonMailModules1.01' -> 'Newton Mail Modules 1.01'"""
    t = re.sub(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)', ' ', folder)
    t = re.sub(r'[\s_]+', ' ', t.replace('_', ' '))
    return t.strip(' -')


def kind_of(pkgs):
    types = [p['type'] for pk in pkgs for p in pk['parts']]
    kinds = [p['kind'] for pk in pkgs for p in pk['parts']]
    if 'form' in types: return 'application'
    if 'book' in types: return 'book'
    if 'font' in types: return 'font'
    if 'dict' in types: return 'dictionary'
    if 'protocol' in kinds: return 'driver'
    if 'soup' in types: return 'data'
    if 'auto' in types: return 'extension'
    return 'other'


def kind_without_packages(category):
    """An entry with no Newton package: software for another computer, source
    code or documents, by where it is filed. curated.json has the exceptions,
    and what is a disk or CD ('disc')."""
    if category[0] in ('macos', 'windows', 'unix'):
        return 'desktop'
    if category[:2] == ['development', 'source']:
        return 'source'
    return 'document'


def compat_of(pkgs):
    """Which Newtons the entry should run on, from what the packages say.
    Inferred, not tested: 'tested' is added when the emulator ran it."""
    plats = [p.get('platform', '') for pk in pkgs for p in pk['parts']]
    min_os = '1.x'
    if any('2.1' in x for x in plats):
        min_os = '2.1'
    elif any(pk['signature'] == 'package1' for pk in pkgs) or any('2.0' in x for x in plats):
        min_os = '2.0'
    sizes = [tuple(p['viewSize']) for pk in pkgs for p in pk['parts'] if p.get('viewSize')]
    w = max((s[0] for s in sizes), default=0)
    h = max((s[1] for s in sizes), default=0)
    small_ok = w <= SMALL_SCREEN[0] and h <= SMALL_SCREEN[1]
    return {
        'minOS': min_os,
        'os1': min_os == '1.x',
        'os20': min_os in ('1.x', '2.0'),
        'os21': True,
        'mp100': min_os == '1.x' and small_ok,       # MessagePad, 100, 110, 120, 130 on 1.x
        'mp120_20': min_os in ('1.x', '2.0') and small_ok,  # 120/130 with Newton 2.0
        'mp2000': True,                               # 2000/2100, Newton 2.1
        'emate': h <= EMATE_HEIGHT if sizes else True,  # landscape 480 x 320
        'viewSize': [w, h] if sizes else None,
        'basis': 'inferred',
    }


# ---------------------------------------------------------------- walking

def unwrap_archive(archive, work):
    """A StuffIt archive still in its MacBinary wrapper, though named .sit:
    unar doesn't know it. Returns the archive alone (or the same path)."""
    with open(archive, 'rb') as f:
        b = f.read(132)
        if len(b) < 132 or b[0] or not 0 < b[1] < 64 or b[74] or b[128:132] not in (b'SIT!', b'Stuf'):
            return archive
        data = f.read(struct.unpack_from('>I', b, 83)[0] - 4)
    inner = os.path.join(work, work_name(archive) + '.inner.sit')
    with open(inner, 'wb') as f:
        f.write(b[128:] + data)
    return inner


def unpack(archive, work):
    dest = os.path.join(work, work_name(archive))
    if not os.path.isdir(dest) and archive.lower().endswith('.sit'):
        archive = unwrap_archive(archive, work)
    if not os.path.isdir(dest):
        tmp = dest + '.tmp'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        r = subprocess.run(['unar', '-q', '-f', '-D', '-o', tmp, archive],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
        if r.returncode != 0 and not os.listdir(tmp):
            shutil.rmtree(tmp)
            return None
        os.rename(tmp, dest)
    return dest


def files_under(top):
    for root, _dirs, names in os.walk(top):
        for n in names:
            yield os.path.join(root, n)


CATEGORY = re.compile(r'^[a-z][a-z_-]*$')
README = re.compile(r'read ?me|about|info|descr|intro', re.I)


def scan_folder(root, rel, names, work, out, origin='unna'):
    """Everything one folder holds: packages (also inside archives), docs,
    images. Sources are paths relative to the folder. A file that lies loose
    in the tree is downloaded from its own path in storage (origin/rel/name,
    as mirrored); only what came out of an archive is copied to unpacked/."""
    rec = {'rel': rel, 'packages': [], 'docs': [], 'images': [], 'archives': [], 'notPackages': [], 'files': []}
    candidates = []
    for n in names:
        f = os.path.join(root, n)
        if os.path.splitext(n.lower())[1] in ARCHIVES and is_archive(f):
            dest = unpack(f, work)
            rec['archives'].append({'file': n, 'unpacked': dest is not None})
            rec['files'].append({'file': n, 'size': os.path.getsize(f), 'role': 'archive'})
            rec['files'][-1]['download'] = loose(origin, rel, n)
            if dest:
                for g in files_under(dest):
                    candidates.append((g, n + '/' + os.path.relpath(g, dest), None))
                    # additions: an archive in the archive is opened too
                    inner = origin == 'added' and g.lower().endswith(ARCHIVES) and is_archive(g) and unpack(g, work)
                    outer = candidates[-1][1]
                    for i in files_under(inner) if inner else ():
                        candidates.append((i, outer + '/' + os.path.relpath(i, inner), None))
        else:
            candidates.append((f, n, loose(origin, rel, n)))
    for f, source, orig in candidates:
        ext = os.path.splitext(f.lower())[1]
        try:
            head = open(f, 'rb').read(140)
        except OSError:
            continue
        if head[:7] == b'package' or (len(head) > 135 and head[128:135] == b'package'):
            try:
                data = open(f, 'rb').read()
                info, ic = describe_package(f, data, source)
                pkgdata, _ = unwrap(data)
                if orig and pkgdata == data:
                    rel_pkg = orig   # installable as it lies in the mirror
                else:
                    # out of an archive, or in a MacBinary wrapper: the package alone
                    name = re.sub(r'[^A-Za-z0-9._ -]+', '_', os.path.basename(source))
                    if not name.lower().endswith('.pkg'):
                        name += '.pkg'
                    rel_pkg = 'unpacked/%s/%s' % (info['sha1'][:12], name)
                    os.makedirs(os.path.join(out, os.path.dirname(rel_pkg)), exist_ok=True)
                    with open(os.path.join(out, rel_pkg), 'wb') as pf:
                        pf.write(pkgdata)
                info['download'] = rel_pkg
                info['_icon'] = ic
                rec['packages'].append(info)
                rec['files'].append({'file': source, 'size': len(data), 'role': 'package', 'download': rel_pkg})
            except (PackageError, struct.error, ValueError) as e:
                rec['notPackages'].append({'file': source, 'why': str(e)})
                rec['files'].append({'file': source, 'size': os.path.getsize(f), 'role': 'broken package'})
                if orig:
                    rec['files'][-1]['download'] = orig
            continue
        item = scan_file(f, source, ext, rec, out, orig)
        if orig and 'download' not in item:
            item['download'] = orig
        rec['files'].append(item)
    return rec


class ScanCache:
    """What scan_folder found in each folder, kept between runs, so a changed
    readme costs seconds and not a reading of the whole archive. A folder is
    read again when a file in it was added, removed or changed (name, size,
    date), when something it stored under OUT is gone, or when an archive or
    picture in it could not be read last time. A change to the code that reads
    files (CODE) makes everything be read again."""
    CODE = ('extract.py', 'documents.py', 'newtonpkg.py', 'rom_icons')

    def __init__(self, path, out, fresh=False):
        self.path, self.out, self.old, self.new, self.read = path, out, {}, {}, 0
        h = hashlib.sha1()
        here = os.path.dirname(os.path.abspath(__file__))
        for name in self.CODE:
            f = os.path.join(here, name)
            for g in sorted(files_under(f)) if os.path.isdir(f) else [f]:
                h.update(open(g, 'rb').read())
        self.code = h.hexdigest()
        if not fresh:
            try:
                with open(path, 'rb') as f:
                    code, old = pickle.load(f)
                if code == self.code:
                    self.old = old
            except Exception:   # none yet, or damaged: read everything
                pass

    def scan(self, root, rel, names, work, origin):
        stats = [os.stat(os.path.join(root, n)) for n in names]
        key = [(n, st.st_size, st.st_mtime_ns) for n, st in zip(names, stats)]
        kept = self.old.get((origin, rel))
        if kept and kept[0] == key and self.whole(kept[1]):
            self.new[origin, rel] = kept
            return pickle.loads(kept[1])
        self.read += 1
        rec = scan_folder(root, rel, names, work, self.out, origin)
        # pickled now: main() goes on to change the record
        self.new[origin, rel] = (key, pickle.dumps(rec))
        return rec

    def whole(self, data):
        rec = pickle.loads(data)
        if not all(a['unpacked'] for a in rec['archives']):
            return False
        for x in rec['files']:
            if x['role'] != 'image' and x['file'].lower().endswith(CONVERT_IMAGES):
                return False
            for p in (x.get('download'), x.get('src')):
                if p and p.startswith(('unpacked/', 'media/')) and not os.path.exists(os.path.join(self.out, p)):
                    return False
        return True

    def save(self):
        if self.read or self.new.keys() != self.old.keys():
            with open(self.path + '.tmp', 'wb') as f:
                pickle.dump((self.code, self.new), f)
            os.replace(self.path + '.tmp', self.path)


def loose(origin, rel, name):
    """A file's path in storage: as it lies in its tree (unna/..., added/...)."""
    return '/'.join(x for x in (origin, '' if rel == '.' else rel, name) if x)


def is_archive(f):
    """A .bin is an archive only if it is MacBinary (ROM images and patches
    are .bin too)."""
    if not f.lower().endswith('.bin'):
        return True
    with open(f, 'rb') as h:
        b = h.read(128)
    return len(b) == 128 and b[0] == 0 and 0 < b[1] < 64 and b[74] == 0 and b[82] == 0


ROM_ICONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rom_icons')


def rom_icon(magic):
    """An icon from the ROM (a magic pointer such as @333), taken from the
    MessagePad 2000 ROM in Einstein and kept in tools/rom_icons/."""
    path = os.path.join(ROM_ICONS, '%d.png' % int(magic))
    return open(path, 'rb').read() if os.path.exists(path) else None


def store(f, out, folder, name):
    """Copy a file into OUT/folder/, named by its content, and return the path
    the site uses."""
    data = open(f, 'rb').read()
    rel_path = '%s/%s/%s' % (folder, hashlib.sha1(data).hexdigest()[:12], name)
    os.makedirs(os.path.join(out, os.path.dirname(rel_path)), exist_ok=True)
    with open(os.path.join(out, rel_path), 'wb') as w:
        w.write(data)
    return rel_path


def use_stored_names(o, out, dirs):
    """Point every link in O at the name the file really has on disk. The same
    file can turn up as Clock.txt and CLOCK.TXT; a Mac's disk keeps the first
    name for both, but the web server only knows that one."""
    for k, v in list(o.items() if isinstance(o, dict) else enumerate(o)):
        if isinstance(v, (dict, list)):
            use_stored_names(v, out, dirs)
        elif isinstance(v, str) and v.startswith(('unpacked/', 'media/')):
            folder, name = os.path.split(v)
            if folder not in dirs:
                full = os.path.join(out, folder)
                dirs[folder] = os.listdir(full) if os.path.isdir(full) else []
            if name not in dirs[folder]:
                same = [n for n in dirs[folder] if n.lower() == name.lower()]
                if same:
                    o[k] = folder + '/' + same[0]


def safe_name(source):
    return re.sub(r'[^A-Za-z0-9._ -]+', '_', os.path.basename(source)) or 'file'


BIG_PICTURE = 1024 * 1024


def scan_file(f, source, ext, rec, out, orig=None):
    """A file that is not a package: its role, and what we keep of it (a
    document's whole text, an image, a PDF for downloading)."""
    size = os.path.getsize(f)
    item = {'file': source, 'size': size}
    if ext == '.pkg':
        rec['notPackages'].append({'file': source, 'why': 'not a Newton package'})
        item['role'] = 'not a package'
        return item
    if (ext in IMAGES or ext in CONVERT_IMAGES) and size > BIG_PICTURE and (orig or '').startswith('added/'):
        item['role'] = 'image'   # a scan: linked where it lies, not copied into the site
        return item
    if ext in IMAGES or ext in CONVERT_IMAGES:
        name = safe_name(source)
        if ext in IMAGES:
            src = store(f, out, 'media', name)
        else:
            tmp = os.path.join(out, '.convert.png')
            r = subprocess.run(['sips', '-s', 'format', 'png', f, '--out', tmp],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            src = store(tmp, out, 'media', os.path.splitext(name)[0] + '.png') if r.returncode == 0 and os.path.exists(tmp) else None
            if os.path.exists(tmp):
                os.remove(tmp)
        if src:
            rec['images'].append({'file': source, 'src': src})
            item['role'] = 'image'
            item['src'] = src
            return item
    doc = documents.read_document(f, source)
    if doc:
        kind, text = doc
        d = {'file': source, 'kind': kind, 'text': text}
        if kind == 'pdf':
            # big: served with the packages (Azure), its text kept here
            d['download'] = orig or store(f, out, 'unpacked', safe_name(source))
            item['download'] = d['download']
        if text or kind == 'pdf':
            rec['docs'].append(d)
        item['role'] = 'document'
        item['kind'] = kind
        return item
    item['role'] = 'other'
    return item


INLINE_TEXT = 32 * 1024   # longer documents are files to read, not page text
ENTRY_TEXT = 256 * 1024   # and past this much in one entry, the rest are too
PREVIEW = 600


def to_storage(d, out, budget):
    """A long document is a file in storage, not text in the entry page: a
    PDF is read as itself; another long document's text is written to
    unpacked/<sha1>/<name>.txt. The page keeps its opening lines."""
    text = d.get('text') or ''
    d['chars'] = len(text)
    if d['kind'] == 'pdf' and d.get('download'):
        d['preview'], d['text'] = text[:PREVIEW], ''
        return
    data = text.encode('utf-8')
    if len(data) <= INLINE_TEXT and len(data) <= budget[0]:
        budget[0] -= len(data)
        return
    over = len(data) <= INLINE_TEXT   # short, but the entry has said enough
    name = os.path.splitext(safe_name(d['file']))[0] + '.txt'
    path = 'unpacked/%s/%s' % (hashlib.sha1(data).hexdigest()[:12], name)
    os.makedirs(os.path.join(out, os.path.dirname(path)), exist_ok=True)
    with open(os.path.join(out, path), 'wb') as w:
        w.write(data)
    d['textDownload'], d['textSize'] = path, len(data)
    d['preview'], d['text'] = ('' if over else text[:PREVIEW]), ''


def doc_order(d):
    """Readmes first, then documents near the top, manuals (PDF), source last;
    of several versions, the newest one's before the others'."""
    return (d['kind'] == 'source', not README.search(d['file']), d['kind'] == 'pdf', d.get('_age', 0), d['file'].count('/'), d['file'].lower())


def short(text, limit=400):
    """A few lines for the list and search: the start of the readme."""
    t = re.sub(r'\s+', ' ', text).strip()
    return t if len(t) <= limit else t[:limit].rsplit(' ', 1)[0] + '…'


def is_category(parts):
    """UNNA's category folders: the top level, a second level named like
    'financial' or 'alarms-clocks-timers', everything above a book, and the
    folders curated.json lists as collections (unrelated software side by
    side, like Apple's sample code)."""
    if len(parts) == 1 or '/'.join(parts) in collections():
        return True
    if len(parts) == 2 and CATEGORY.match(parts[1]):
        return True
    return parts[0] == 'books' and len(parts) == 2


def app_root(rel):
    """The folder an app's entry belongs to: the first folder below its
    category. None for files lying in a category folder itself."""
    parts = rel.split('/')
    for i in range(1, len(parts) + 1):
        if not is_category(parts[:i]):
            return '/'.join(parts[:i])
    return None


def stem(source):
    return norm(os.path.splitext(source.split('/')[0])[0])


def prefixed(rec, sub):
    """The record's items with sources relative to an ancestor folder."""
    if not sub:
        return rec
    r = dict(rec)
    for k in ('packages', 'docs', 'notPackages', 'archives', 'images', 'files'):
        r[k] = [dict(x) for x in rec[k]]
        for x in r[k]:
            x['file'] = sub + '/' + x['file']
    return r


def together():
    """curated.json's _together: book folders that are one work in several parts."""
    cur = json.load(open(CURATED)) if os.path.exists(CURATED) else {}
    return set(cur.get('_together', []))


def versions(roots, loose):
    """curated.json's _versions: folders that are versions of one software,
    newest first, shown as one entry: {"drivers/ata/ATASupport":
    ["ATASupport1.0RC6.1", ...]}. An archive lying in the category folder
    itself (LOOSE: its groups by path) is named with its extension. Takes them
    out of ROOTS and LOOSE and returns their groups. The newest one gives the
    title, kind, compat and icon."""
    cur = json.load(open(CURATED)) if os.path.exists(CURATED) else {}
    out = []
    for name, folders in cur.get('_versions', {}).items():
        parent, base = os.path.split(name)
        found = [f for f in folders if parent + '/' + f in roots or parent + '/' + f in loose]
        for f in sorted(set(folders) - set(found)):
            print('curated.json: _versions: no folder or archive %s/%s' % (parent, f), file=sys.stderr)
        if not found:
            continue
        recs, former = [], []
        for i, f in enumerate(found):
            if parent + '/' + f in roots:
                label, items = f, [prefixed(r, f) for r in roots.pop(parent + '/' + f)]
                former.append(slug(parent + '/' + f))
            else:   # its files already lie under the archive's name
                label, items = ARCHIVE_EXT.sub('', f), [loose.pop(parent + '/' + f)]
                former.append(slug(parent + '/' + items[0]['key']))
            release = label[len(base):].strip(' -_') if label.startswith(base) else label
            for r in items:
                for pk in r['packages']:
                    pk['release'] = release or f
                    pk['_older'] = i > 0
                for d in r['docs']:
                    d['_age'] = i
                recs.append(r)
        g = merge(parent, base, recs)
        g['id'] = slug(name)
        g['formerIds'] = [x for x in former if x != g['id']]
        out.append(g)
    return out


def addition(info, path, file):
    """What additions.json says of a file: under its own path, or that of a
    folder it is in."""
    p = path + '/' + file
    while p:
        if p in info:
            return info[p]
        p = p.rpartition('/')[0]
    return None


def merge(path, folder, recs):
    g = {'path': path, 'folder': folder, 'packages': [], 'docs': [], 'images': [], 'archives': [], 'notPackages': [], 'files': []}
    for r in recs:
        for k in ('packages', 'docs', 'images', 'archives', 'notPackages', 'files'):
            g[k].extend(r[k])
    return g


def split_by_stem(rec):
    """Loose files in a category folder: one group per package or archive,
    with the readme of the same name."""
    groups = {}
    for pk in rec['packages']:
        groups.setdefault(stem(pk['file']), []).append(pk)
    out = []
    for key, pkgs in groups.items():
        top = pkgs[0]['file'].split('/')[0]
        g = merge(rec['rel'], os.path.splitext(top)[0], [])
        g['packages'] = pkgs
        g['docs'] = [d for d in rec['docs'] if stem(d['file']) == key or d['file'].startswith(top + '/')]
        g['archives'] = [a for a in rec['archives'] if a['file'] == top]
        mine = lambda x: stem(x['file']) == key or x['file'].startswith(top + '/')
        g['images'] = [i for i in rec['images'] if mine(i)]
        g['files'] = [x for x in rec['files'] if mine(x)]
        g['key'] = key
        out.append(g)
    return out


def split_books(g):
    """A folder of books: one entry per book title (editions for other screens
    share the title)."""
    titles = {}
    for pk in g['packages']:
        t = choose_title(g['folder'], [pk])[0]
        titles.setdefault(norm(re.sub(r'\(.*?\)|\b(emate|mp2k|classic|landscape|2up)\b', '', t, flags=re.I)) or t, []).append(pk)
    if len(titles) <= 1:
        return [g]
    out = []
    for key, pkgs in titles.items():
        h = dict(g)
        h['packages'] = pkgs
        stems = {stem(pk['file']) for pk in pkgs}
        h['docs'] = [d for d in g['docs'] if stem(d['file']) in stems]
        h['folder'] = os.path.splitext(pkgs[0]['file'].split('/')[-1])[0]
        h['key'] = key
        out.append(h)
    return out


def main():
    # extract.py [MIRROR OUT [WORK]] [--also DIR] [--fresh]: with no arguments, the trees
    # named in sources.json, into site/data
    args = sys.argv[1:]
    repo = os.path.dirname(os.path.normpath(CURATED))
    sources = json.load(open(os.path.join(repo, 'sources.json')))
    also = os.path.join(repo, sources['added'])
    fresh = '--fresh' in args
    if fresh:
        args.remove('--fresh')
    if '--also' in args:
        i = args.index('--also')
        also = args[i + 1]
        del args[i:i + 2]
    # normalized: archives are cached under their path (.work/<slug of path>)
    mirror = os.path.normpath(os.path.abspath(args[0] if args else os.path.join(repo, sources['unna'])))
    out = args[1] if len(args) > 1 else os.path.join(repo, 'site', 'data')
    work = args[2] if len(args) > 2 else os.path.join(repo, '.work')
    also = os.path.normpath(os.path.abspath(also))
    if not os.path.isdir(also):
        also = None
    # out/unna and out/added: the trees themselves, so a local site serves
    # files from the same paths as storage does
    for link, tree in (('unna', mirror), ('added', also)):
        lp = os.path.join(out, link)
        if tree and not os.path.lexists(lp):
            os.symlink(tree, lp)
    added_info = json.load(open(os.path.join(repo, 'additions.json'))) if os.path.exists(os.path.join(repo, 'additions.json')) else {}
    os.makedirs(os.path.join(out, 'unpacked'), exist_ok=True)
    os.makedirs(os.path.join(out, 'icons'), exist_ok=True)
    os.makedirs(work, exist_ok=True)
    documents.CACHE = os.path.join(work, 'documents')
    # 1. what every folder holds
    cache = ScanCache(os.path.join(work, 'scan.pickle'), out, fresh)
    roots, loose = {}, []
    whole = together()
    for tree in [mirror] + ([also] if also else []):
        for root, dirs, names in os.walk(tree):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            names = sorted(n for n in names if not n.endswith('.part') and not n.startswith('.'))
            if not names:
                continue
            rel = os.path.relpath(root, tree)
            rec = cache.scan(root, rel, names, work, 'added' if tree == also else 'unna')
            for k in ('packages', 'files'):
                for x in rec[k]:
                    x['_from'] = 'added' if tree == also else 'unna'
            top = app_root(rel)
            if top is None:
                loose.append(rec)
            else:
                roots.setdefault(top, []).append(prefixed(rec, os.path.relpath(rel, top) if rel != top else ''))
    cache.save()
    print('read %d of %d folders; the others have not changed' % (cache.read, len(cache.new)))
    # 2. group into entries
    by_file = {}   # loose files of the category folders, one group per package or archive
    for rec in loose:
        for g in split_by_stem(rec):
            by_file[g['path'] + '/' + g['packages'][0]['file'].split('/')[0]] = g
    groups = versions(roots, by_file)
    for top, recs in roots.items():
        if top.startswith('books/'):
            # a book folder per folder that holds books; docs-only folders join their parent
            if top in whole:
                groups.append(merge(top, os.path.basename(top), recs))
                continue
            by_folder = {}
            for r in recs:
                sub = os.path.dirname(r['packages'][0]['file']) if r['packages'] else None
                by_folder.setdefault(sub, []).append(r)
            docs_only = by_folder.pop(None, [])
            if not by_folder:
                groups.append(merge(top, os.path.basename(top), docs_only))
                continue
            for i, (sub, rs) in enumerate(sorted(by_folder.items())):
                path = top + ('/' + sub if sub else '')
                g = merge(path, os.path.basename(path), rs + (docs_only if i == 0 else []))
                groups.extend(split_books(g))
        else:
            groups.append(merge(top, os.path.basename(top), recs))
    groups.extend(by_file.values())
    entries = []
    ids = set()
    for g in groups:
        pkgs = g['packages']
        if not pkgs and not g['docs'] and not g['images'] and not g['files']:
            continue
        path = g['path']
        eid = g.get('id') or slug(path + ('/' + g['key'] if g.get('key') else ''))
        while eid in ids:
            eid += '-2'
        ids.add(eid)
        parts = path.split('/')
        cat = parts if g.get('key') or g.get('id') else parts[:-1] or parts
        entry = {'id': eid, 'path': path, 'category': cat, 'folder': g['folder'],
                 'packages': pkgs, 'docs': sorted(g['docs'], key=doc_order),
                 'images': g['images'], 'archives': g['archives'], 'notPackages': g['notPackages'], 'files': g['files']}
        if g.get('formerIds'):
            entry['formerIds'] = g['formerIds']   # links to these still work
        for d in entry['docs']:
            d.pop('_age', None)
        # of several versions, the newest speaks for the entry
        lead = [pk for pk in pkgs if not pk.get('_older')] or pkgs
        # additions: a whole entry, or files added to one the 2006 copy has. A book
        # or a loose file shares its folder with others, so only its packages count
        shared = pkgs and (path.startswith('books/') or g.get('key'))
        extra = [x for x in (pkgs if shared else g['files'] + pkgs) if x.get('_from') == 'added']
        if extra:
            info = next((i for i in (addition(added_info, path, x['file']) for x in extra) if i), None)
            if not info:
                print('added software not in additions.json: %s' % path, file=sys.stderr)
                info = {}
            if len(extra) == len(pkgs if shared else g['files'] + pkgs):
                entry['origin'] = 'added'
                entry['addedOn'] = info.get('added')
            else:
                entry['updatedOn'] = info.get('added')
            entry['provenance'] = info.get('source')
            if info.get('unna'):
                entry['atUnna'] = True   # filed at UNNA after the 2006 copy
        entry['title'], title_pkg = choose_title(entry['folder'], lead)
        entry['appSymbols'] = sorted({p['app'] for pk in pkgs for p in pk['parts'] if p.get('app')})
        # the kind of the package the title came from, else of all the main ones
        entry['kind'] = kind_of([title_pkg] if title_pkg else main_packages(entry['folder'], lead)) if pkgs else kind_without_packages(cat)
        for pk in pkgs:
            pk['role'] = package_role(pk, entry['kind'], title_pkg, entry['folder'])
            if pk['role'] == 'part' and title_pkg is None:
                pk['role'] = 'main'
            if pk.pop('_older', False) and pk['role'] in ('main', 'installer'):
                pk['role'] = 'alt'
        if pkgs:
            entry['compat'] = compat_of(lead)
        entry['signatures'] = sorted({s.split(':', 1)[1] for s in entry['appSymbols'] if ':' in s})
        primary = next((d for d in entry['docs'] if d['text'] and d['kind'] != 'source'), None)
        entry['summary'] = short(primary['text']) if primary else None
        # the icon of the package the title came from, else the first one
        icon = None
        for pk in lead:
            if any((p.get('title') or pk['name']) == entry['title'] for p in pk['parts']) and pk.get('_icon'):
                icon = pk['_icon']
                break
        icon = icon or next((pk['_icon'] for pk in main_packages(entry['folder'], lead) if pk.get('_icon')), None)
        for pk in pkgs:
            pk.pop('_icon', None)
        if icon:
            open(os.path.join(out, 'icons', eid + '.png'), 'wb').write(icon)
            entry['icon'] = 'icons/%s.png' % eid
        entries.append(entry)
    # a document that ships with many entries (a publisher's product catalog)
    # describes none of them: put it after the entry's own documents
    seen = {}
    for e in entries:
        for d in e['docs']:
            if d['text']:
                h = hashlib.sha1(d['text'].encode('utf-8', 'replace')).hexdigest()
                d['_h'] = h
                seen.setdefault(h, set()).add(e['id'])
    for e in entries:
        for d in e['docs']:
            d['shared'] = len(seen.get(d.get('_h'), ())) >= 3
        e['docs'].sort(key=lambda d: d['shared'])   # stable: keeps the order otherwise
        for d in e['docs']:
            d.pop('_h', None)
            if not d['shared']:
                d.pop('shared')
        primary = next((d for d in e['docs'] if d['text'] and d['kind'] != 'source'), None)
        e['summary'] = short(primary['text']) if primary else None
    # the most common icon is NTK's default one: flag it, so the site can tell
    counts = {}
    for e in entries:
        if e.get('icon'):
            h = hashlib.sha1(open(os.path.join(out, e['icon']), 'rb').read()).hexdigest()
            e['_iconHash'] = h
            counts[h] = counts.get(h, 0) + 1
    generic = {h for h, n in counts.items() if n >= 10}
    for e in entries:
        h = e.pop('_iconHash', None)
        if h:
            e['genericIcon'] = h in generic
    apply_curation(entries)
    # one- or two-sentence descriptions (tools/describe.py), by entry id
    desc_path = os.path.join(os.path.dirname(CURATED), 'descriptions.json')
    descs = json.load(open(desc_path)) if os.path.exists(desc_path) else {}
    for e in entries:
        d = descs.get(e['id'])
        if d:
            e['description'], e['descriptionSource'] = d['text'], d['source']
    # the whole of every entry (documents in full, images, every file) in
    # entries/<id>.json; catalog.json keeps what the list and search need
    shutil.rmtree(os.path.join(out, 'entries'), ignore_errors=True)
    os.makedirs(os.path.join(out, 'entries'))
    dirs = {}
    for e in entries:
        budget = [ENTRY_TEXT]
        for pk in e['packages']:
            pk.pop('_from', None)
        e['files'] = [dict({k: v for k, v in x.items() if k != '_from'},
                           **({'added': True} if x.get('_from') == 'added' else {})) for x in e['files']]
        for d in e['docs']:   # readmes first (doc_order): they stay on the page
            to_storage(d, out, budget)
        detail = {'id': e['id'], 'docs': e['docs'], 'images': e['images'], 'files': e.pop('files'),
                  'notPackages': e['notPackages']}
        use_stored_names(detail, out, dirs)
        use_stored_names(e, out, dirs)
        with open(os.path.join(out, 'entries', e['id'] + '.json'), 'w') as f:
            json.dump(detail, f, indent=1, ensure_ascii=False)
        e['docs'] = [{k: v for k, v in d.items() if k not in ('text', 'preview')} for d in e['docs']]
        e['images'] = len(e['images'])
    # who made what: signature -> developer, curated.json's _developers first
    devs = developers(entries)
    cur = json.load(open(CURATED)) if os.path.exists(CURATED) else {}
    devs.update(cur.get('_developers', {}))
    # what needs what: curated "requires" lists, and the other way round
    by_id = {e['id']: e for e in entries}
    for e in entries:
        for rid in e.get('requires', []):
            if rid in by_id:
                by_id[rid].setdefault('requiredBy', []).append(e['id'])
            elif ' ' not in rid:   # a name with spaces is software not in the archive
                print('curated.json: %s requires %s, which is not an entry' % (e['id'], rid), file=sys.stderr)
    with open(os.path.join(out, 'catalog.json'), 'w') as f:
        json.dump({'source': 'UNNA (unna.org), 2006 snapshot, and software added since', 'developers': devs, 'entries': entries}, f, indent=1, default=str)
    # nothing fails quietly: say what could not be read
    bad_parts = [(e['id'], pk['file'], p['error']) for e in entries for pk in e['packages'] for p in pk['parts'] if p.get('error')]
    bad_pkgs = [(e['id'], x['file'], x['why']) for e in entries for x in e['notPackages']]
    unread = [(e['id'], a['file']) for e in entries for a in e['archives'] if not a['unpacked']]
    for label, items in (('parts that could not be decoded', bad_parts), ('files named .pkg that are not packages', bad_pkgs),
                         ('archives that could not be unpacked', unread)):
        if items:
            print('%d %s, e.g.:' % (len(items), label), file=sys.stderr)
            for item in items[:5]:
                print('   ', ' | '.join(str(x) for x in item), file=sys.stderr)
    n_pkgs = sum(len(e['packages']) for e in entries)
    print('%d entries, %d packages, %d icons' % (len(entries), n_pkgs, sum(1 for e in entries if e.get('icon'))))


if __name__ == '__main__':
    main()
