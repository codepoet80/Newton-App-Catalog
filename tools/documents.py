"""Text from the documents in the archive, all of it.

read_document(path) gives (kind, text) for a readme, a Word, RTF or HTML
document or a PDF, or None for anything that isn't a document. Formats macOS
can read go through textutil (Word, RTF, HTML) and pdftotext (PDF); plain text
is decoded as Mac Roman, Windows or UTF-8, whichever it looks like.
"""
import os, re, subprocess, unicodedata

TEXT_EXTS = {'', '.txt', '.text', '.me', '.1st', '.readme', '.read', '.eng', '.reg', '.nfo', '.info',
             '.asc', '.ascii', '.doc', '.wri', '.msw', '.word', '.rtf', '.htm', '.html', '.shtml',
             '.pdf', '.docx', '.ger', '.deu', '.fra', '.fre', '.jpn', '.faq', '.lst', '.log', '.diz'}
SOURCE_EXTS = {'.s', '.t', '.c', '.h', '.cp', '.cpp', '.a', '.r', '.mac', '.ns', '.nsc', '.java',
               '.p', '.pas', '.bas', '.f', '.lay', '.layout', '.proj', '.pro', '.make', '.mk'}
TEXTUTIL = {'.doc': 'doc', '.docx': 'docx', '.rtf': 'rtf', '.htm': 'html', '.html': 'html', '.shtml': 'html',
            '.word': 'doc', '.msw': 'doc'}


def _run(cmd, timeout=120):
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None


def decode_text(data):
    """Bytes of an old text file: UTF-8 if it is, Windows if it has CRLF line
    ends or Windows punctuation, otherwise Mac Roman."""
    if data.startswith(b'\xef\xbb\xbf'):
        data = data[3:]
    try:
        text = data.decode('utf-8')
        if any(ord(c) > 127 for c in text):
            return text
    except UnicodeDecodeError:
        pass
    if b'\r\n' in data or re.search(rb'[\x91-\x97]', data) and not b'\r' in data.replace(b'\r\n', b''):
        text = data.decode('cp1252', 'replace')
    else:
        text = data.decode('mac_roman', 'replace')
    return text


def looks_like_text(data):
    if not data:
        return False
    sample = data[:4096]
    if b'\0' in sample:
        return False
    printable = sum(1 for b in sample if b >= 32 or b in (9, 10, 13, 12))
    return printable / len(sample) > 0.95


def strings(data, min_len=5):
    """The readable runs of a binary document (Windows Write, old Word)."""
    runs = re.findall(rb'[\x20-\x7e\x80-\xff\r\n\t]{%d,}' % min_len, data)
    return '\n'.join(decode_text(r) for r in runs)


SKIP_GROUPS = {'fonttbl', 'colortbl', 'stylesheet', 'info', 'pict', 'header', 'footer', 'headerl', 'headerr',
               'footerl', 'footerr', 'object', 'listtable', 'listoverridetable', 'revtbl', 'rsidtbl', 'xmlnstbl',
               'themedata', 'datastore', 'latentstyles', 'fldinst', 'bkmkstart', 'bkmkend', 'nonshppict'}


def rtf_to_text(data):
    """Plain text of an RTF document, for the ones textutil refuses."""
    enc = 'mac_roman' if b'\\mac' in data[:200] else 'cp1252'
    out, stack, skip, uc_skip = [], [], False, 0
    tokens = re.finditer(rb"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|([\r\n]+)|([^\\{}\r\n]+)", data, re.I)
    for m in tokens:
        word, num, hexc, sym, brace, nl, text = m.groups()
        if brace == b'{':
            stack.append(skip)
            continue
        if brace == b'}':
            skip = stack.pop() if stack else False
            continue
        if nl:
            continue
        if sym is not None:
            if sym == b'*':
                skip = True
            elif not skip and sym in (b'\\', b'{', b'}'):
                out.append(sym.decode())
            elif not skip and sym == b'~':
                out.append('\u00a0')
            continue
        if word is not None:
            w = word.decode().lower()
            if w in SKIP_GROUPS:
                skip = True
            elif skip:
                continue
            elif w in ('par', 'line', 'sect', 'page'):
                out.append('\n')
            elif w == 'tab':
                out.append('\t')
            elif w == 'u' and num:
                out.append(chr(int(num) % 65536))
                uc_skip = 1
            elif w in ('emdash', 'endash'):
                out.append('\u2014' if w == 'emdash' else '\u2013')
            elif w in ('lquote', 'rquote'):
                out.append('\u2018' if w == 'lquote' else '\u2019')
            elif w in ('ldblquote', 'rdblquote'):
                out.append('\u201c' if w == 'ldblquote' else '\u201d')
            elif w == 'bullet':
                out.append('\u2022')
            continue
        if skip:
            continue
        if hexc is not None:
            if uc_skip:
                uc_skip = 0
                continue
            out.append(bytes([int(hexc, 16)]).decode(enc, 'replace'))
            continue
        if text:
            out.append(text.decode(enc, 'replace'))
    return ''.join(out)


DICTIONARY = '/usr/share/dict/words'
# words of the 1990s that the system dictionary (Webster's 1934) lacks
MODERN = set('''email emails online offline download downloads downloaded upload uploads website websites
shareware freeware postcardware software hardware backup backups setup login logon username usernames
homepage newsgroup newsgroups desktop laptop palmtop keyboard database databases filename filenames
workaround toolbar checkbox popup popups dropdown internet intranet modem modems fax faxes faxed
pager pagers webpage webmaster bitmap bitmaps screenshot screenshots handheld handhelds stylus
messagepad notepad newtonscript appletalk localtalk powerbook macintosh hotkey hotkeys plugin plugins
readme versus etc'''.split())
_dictionary = None


def dictionary():
    global _dictionary
    if _dictionary is None:
        try:
            _dictionary = {w.strip().lower() for w in open(DICTIONARY)} | MODERN
        except OSError:
            _dictionary = set()
    return _dictionary


def is_word(w, d):
    """In the dictionary, or a regular form of a word that is (the
    dictionary has 'change' and 'register', not 'changed', 'registering')."""
    if w in d:
        return True
    for end, back in (('s', ''), ('es', ''), ('ies', 'y'), ('ied', 'y'), ('ier', 'y'), ('iest', 'y'), ('est', 'e'), ('ed', ''), ('ed', 'e'), ('d', ''), ('ing', ''), ('ing', 'e'),
                      ('er', ''), ('er', 'e'), ('ers', ''), ('ers', 'e'), ('ly', ''), ('ily', 'y'), ('est', ''),
                      ('ment', ''), ('ments', ''), ('ness', ''), ('able', ''), ('ation', 'e'), ('ations', 'e')):
        if w.endswith(end) and len(w) - len(end) >= 2:
            stem = w[:-len(end)] + back
            if stem in d:
                return True
            # doubled consonant: 'stopped', 'running'
            if end in ('ed', 'ing', 'er') and len(stem) > 2 and stem[-1] == stem[-2] and stem[:-1] in d:
                return True
    return False


# short words that end or start most lines a wrap ran together ('the|name',
# 'it|right', 'a|small'); compound words ('desk|top') are made of others
FUNCTION_WORDS = set("""a i an the to of in on at is it as be by or and for you your we our us this that
these those with from not can will are was were has have had do does if so no its my me he she they them
their there then than which who what when where how all any each one into also but may must should would
could about""".split())
SPELL_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spell', 'known.swift')
SPELL_BIN = os.path.expanduser('~/Library/Caches/Newton-App-Catalog/known')


def spelled(words):
    """The words macOS's spelling checker knows (an empty set without it)."""
    if not words:
        return set()
    if not os.path.exists(SPELL_BIN):
        os.makedirs(os.path.dirname(SPELL_BIN), exist_ok=True)
        if subprocess.run(['swiftc', '-O', SPELL_SRC, '-o', SPELL_BIN], capture_output=True).returncode:
            return set()
    r = subprocess.run([SPELL_BIN], input='\n'.join(words), capture_output=True, text=True)
    return set(r.stdout.split())


def unjoin(text, words):
    """'itright' -> 'it right': two words a lost line break ran together. A
    run that comes once in the text and is no dictionary word is split when
    one side is a function word ('the|name'), or else when the spelling
    checker does not know it and both sides are words it knows."""
    d = dictionary()
    runs = {w for w in re.findall(r"(?<![.@/\w])[A-Za-z]?[a-z]+(?![\w@]|\.\w)", text)
            if len(w) >= 5 and words.get(w.lower(), 0) <= 1 and not is_word(w.lower(), d)}
    if not runs:
        return text
    parts = {w.lower()[:k] for w in runs for k in range(1, len(w))} | {w.lower()[k:] for w in runs for k in range(1, len(w))}
    known = spelled(sorted({w.lower() for w in runs} | parts))
    ok = lambda x: x in known or is_word(x, d)

    def fix(m):
        w = m.group(0)
        if w not in runs:
            return w
        low = w.lower()
        best, best_score = None, 0
        for k in range(1, len(w)):
            a, b = low[:k], low[k:]
            if len(a) == 1 and a not in ('a', 'i') or len(b) < 2:
                continue
            func = a in FUNCTION_WORDS or b in FUNCTION_WORDS
            if func:
                other = b if a in FUNCTION_WORDS else a
                if len(other) < 3 or not is_word(other, d) or low in known and len(other) < 4:
                    continue   # 'the|sitate': a typo; 'by|tes': the word 'bytes'
            else:
                if low in known or len(a) < 4 or len(b) < 4 or not (is_word(a, d) and is_word(b, d)):
                    continue   # a compound ('desktop') or a typo ('compatable')
            # by the rarer half: 'there|is', not 'the|reis'
            score = (2 if func else 0) + min(words.get(a, 0), words.get(b, 0)) + min(len(a), len(b)) / 10.0
            if score > best_score:
                best, best_score = k, score
        return w[:best] + ' ' + w[best:] if best else w
    return re.sub(r"(?<![.@/\w])[A-Za-z]?[a-z]+(?![\w@]|\.\w)", fix, text)


def lost_breaks(text):
    """Text that lost its line breaks: fewer than one in 400 characters,
    where a readme has one every line."""
    return (len(text) > 200 and text.count('\n') < len(text) / 400.0
            and len(re.findall(r"[a-z]{2}[.!?][A-Z]", text)) >= 3)


def restore_breaks(text):
    """Put back the line breaks a file lost on the way into the archive (a
    text-mode transfer that dropped Mac line endings). Where a line ended, the
    next one now runs straight on: 'Contents1\t\tWelcome', 'yourself.A-Zoo',
    'NotePadTable'. Break there; split a word at a capital only when one side
    is a word of its own elsewhere in the text, so 'NotePad' stays whole."""
    if not lost_breaks(text):
        return text
    words = {}
    for w in re.findall(r"[A-Za-z][A-Za-z’']*", text):
        words[w] = words.get(w, 0) + 1
    # a heading's number: 'Registration1.1\t\t', 'Inc.1.3.1\t\t'
    text = re.sub(r"([A-Za-z)’”\"])(\.?)((?:\d+\.)*\d+\t)", r'\1\2\n\3', text)
    text = re.sub(r"(?<=[^\d.\n])[ \t]+((?:\d+\.)*\d+\t)", r'\n\1', text)
    # a sentence's end against the next line's start
    text = re.sub(r"([a-z]{2}[.!?:;)”\"])([A-Z“\"(•])", r'\1\n\2', text)

    def split(m):
        w = m.group(0)
        if words.get(w, 0) > 1:
            return w   # a name used as it is
        best, best_score = None, 0
        for k in range(1, len(w)):
            if w[k - 1].islower() and w[k].isupper():
                score = words.get(w[:k], 0) + words.get(w[k:], 0)
                if score > best_score:
                    best, best_score = k, score
        if not best:
            return w
        # after a short line (a title, a heading) a new line; in the middle
        # of a running sentence, a line that wrapped: a space
        line = m.start() - (m.string.rfind('\n', 0, m.start()) + 1)
        return w[:best] + ('\n' if line < 60 else ' ') + w[best:]
    text = re.sub(r"[A-Za-z’']*[a-z][A-Z][A-Za-z’']*", split, text)
    # within a paragraph, a line that wrapped ran into the next: a space
    lower = {}
    for w in re.findall(r"[A-Za-z]+", text):
        lower[w.lower()] = lower.get(w.lower(), 0) + 1
    return unjoin(text, lower)


def tidy(text):
    text = text.replace('\u2028', '\n').replace('\u2029', '\n\n')
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\x0c', '\n')
    text = unicodedata.normalize('NFC', text)
    text = re.sub(r'[\x00-\x08\x0b\x0e-\x1f\x7f]', '', text)
    if '\n' not in text.strip() and len(text) > 200:
        # line breaks lost on the way into the archive: underlines and runs of
        # spaces were where they were
        text = re.sub(r'[-=_*]{4,}', '\n\n', text)
        text = re.sub(r'[ \t]{4,}', '\n', text)
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{4,}', '\n\n\n', text)
    return text.strip()


CACHE = None   # a folder: conversions kept by content, for runs after the first


def read_document(path, name=None):
    """(kind, full text) or None. kind: text, word, rtf, html, pdf, source."""
    if CACHE:
        import hashlib, json
        try:
            key = hashlib.sha1(open(path, 'rb').read()).hexdigest() + os.path.splitext((name or path).lower())[1]
        except OSError:
            return None
        cached = os.path.join(CACHE, key + '.json')
        if os.path.exists(cached):
            r = json.load(open(cached))
            return repaired(r) if r else None
        r = _read_document(path, name)
        os.makedirs(CACHE, exist_ok=True)
        with open(cached + '.tmp', 'w') as f:
            json.dump(r, f)
        os.replace(cached + '.tmp', cached)
        return repaired(r)
    return repaired(_read_document(path, name))


def repaired(r):
    """Plain text that lost its line breaks in transit, with them put back."""
    if not r:
        return r
    kind, text = r[0], r[1]
    if kind in ('text', 'source') and lost_breaks(text):
        text = tidy(restore_breaks(text))
    return (kind, text)


def _read_document(path, name=None):
    name = name or os.path.basename(path)
    ext = os.path.splitext(name.lower())[1]
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    if size == 0:
        return None
    if ext == '.pdf':
        text = _run(['pdftotext', '-enc', 'UTF-8', '-q', path, '-'])
        return ('pdf', tidy(text)) if text and text.strip() else ('pdf', '')
    with open(path, 'rb') as f:
        data = f.read()
    if ext in TEXTUTIL or data.startswith(b'{\\rtf') or data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        fmt = 'rtf' if data.startswith(b'{\\rtf') else 'doc' if data[:4] == b'\xd0\xcf\x11\xe0' else TEXTUTIL.get(ext)
        if fmt == 'html':
            enc = 'utf-8'
            try:
                data.decode('utf-8')
            except UnicodeDecodeError:
                enc = 'windows-1252' if b'\r\n' in data else 'macintosh'
            text = _run(['textutil', '-format', 'html', '-inputencoding', enc, '-convert', 'txt',
                         '-encoding', 'UTF-8', '-stdout', path])
        else:
            text = _run(['textutil', '-format', fmt, '-convert', 'txt', '-encoding', 'UTF-8', '-stdout', path])
        if text and text.strip():
            kind = {'rtf': 'rtf', 'html': 'html'}.get(fmt, 'word')
            return kind, tidy(text)
        if fmt == 'rtf' or data.startswith(b'{\\rtf'):
            text = tidy(rtf_to_text(data))
            if text:
                return 'rtf', text
    if looks_like_text(data):
        kind = 'source' if ext in SOURCE_EXTS else 'text'
        if ext not in TEXT_EXTS and ext not in SOURCE_EXTS and not re.fullmatch(r'\.\w{1,4}', ext or '.x'):
            return None
        return kind, tidy(decode_text(data))
    if ext in ('.doc', '.wri', '.msw', '.word'):
        text = tidy(strings(data[128:] if ext == '.wri' else data))
        return ('word', text) if len(text) > 40 else None
    return None
