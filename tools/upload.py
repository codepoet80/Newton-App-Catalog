#!/usr/bin/env python3
"""Upload the catalog's files to an Azure Blob Storage container.

    upload.py [--dry-run] [--only unna,added,unpacked] [--update]

Reads config.json at the top of this project (gitignored; copy
example-config.json): the container's URL, a SAS token for it, and the plain
HTTP host it is served at. The SAS token needs Read, Add, Create, Write and
List, and should not have Delete: nothing here ever deletes.

What goes where in the container, laid out as the mirror is:

  unna/...                 the UNNA mirror, exactly as fetched
  added/...                the software this catalog adds, as it came
  unpacked/<sha1>/<name>   site/data/unpacked: packages and PDFs that came
                           out of archives (a Newton can't open a .sit)

The site links a file that lies loose in the mirror to its own path, and only
what came out of an archive to unpacked/. unpacked/ is content-addressed: a
name never changes and is never sent twice. A file under unna/ or added/
already there with other contents is reported, and replaced only with --update.

The container is listed first, so a run sends only what is missing. Then
site/config.json gets packageHost = public_host, so the site's download
links point at the container.
"""
import argparse, base64, hashlib, json, mimetypes, os, socket, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CONFIG = os.path.join(REPO, 'config.json')
API_VERSION = '2021-08-06'
BLOCK = 4 * 1024 * 1024
TYPES = {'.pkg': 'application/x-newton-compatible-pkg', '.pdf': 'application/pdf', '.txt': 'text/plain; charset=utf-8',
         '.hqx': 'application/mac-binhex40', '.sit': 'application/x-stuffit', '.zip': 'application/zip'}


class Container:
    """A Blob container, reached with a SAS token."""

    def __init__(self, url, sas):
        self.url = url.rstrip('/')
        self.sas = sas.lstrip('?')

    def _call(self, method, name='', query=None, body=None, headers=None, tries=6):
        q = (urllib.parse.urlencode(query) + '&' if query else '') + self.sas
        url = self.url + ('/' + urllib.parse.quote(name) if name else '') + '?' + q
        h = dict(headers or {}, **{'x-ms-version': API_VERSION})
        for attempt in range(tries):
            try:
                req = urllib.request.Request(url, data=body, method=method, headers=h)
                with urllib.request.urlopen(req, timeout=300) as r:
                    return r.read()
            except urllib.error.HTTPError as ex:
                if ex.code < 500 and ex.code != 408 or attempt == tries - 1:
                    raise
            except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError):
                # a dropped connection: wait, then again (2, 4, 8... seconds)
                if attempt == tries - 1:
                    raise
            time.sleep(2 ** (attempt + 1))

    def listing(self, prefix=''):
        """{name: (size, MD5 in base64 or None)} of every blob under prefix."""
        out, marker = {}, None
        while True:
            q = {'restype': 'container', 'comp': 'list', 'maxresults': '5000'}
            if prefix:
                q['prefix'] = prefix
            if marker:
                q['marker'] = marker
            root = ET.fromstring(self._call('GET', query=q))
            for b in root.iter('Blob'):
                out[b.findtext('Name')] = (int(b.findtext('Properties/Content-Length') or 0),
                                           b.findtext('Properties/Content-MD5') or None)
            marker = root.findtext('NextMarker')
            if not marker:
                return out

    def put(self, name, path, immutable):
        ext = os.path.splitext(name)[1].lower()
        ctype = TYPES.get(ext) or mimetypes.guess_type(name)[0] or 'application/octet-stream'
        props = {'x-ms-blob-content-type': ctype,
                 'x-ms-blob-cache-control': 'public, max-age=31536000, immutable' if immutable else 'public, max-age=86400'}
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            if size <= BLOCK:
                self._call('PUT', name, body=f.read(), headers=dict(props, **{
                    'x-ms-blob-type': 'BlockBlob', 'Content-Type': ctype}))
                return
            # big: in blocks, so a dropped connection repeats one block, not the file
            ids = []
            while True:
                chunk = f.read(BLOCK)
                if not chunk:
                    break
                bid = base64.b64encode(b'%08d' % len(ids)).decode()
                self._call('PUT', name, query={'comp': 'block', 'blockid': bid}, body=chunk)
                ids.append(bid)
        xml = '<?xml version="1.0" encoding="utf-8"?><BlockList>%s</BlockList>' % ''.join(
            '<Latest>%s</Latest>' % i for i in ids)
        self._call('PUT', name, query={'comp': 'blocklist'}, body=xml.encode(), headers=props)


def differs(path, size, there):
    """Another size, or the same size with other contents. Azure has no MD5 of files sent in blocks."""
    if there[0] != size:
        return True
    if not there[1]:
        return False
    with open(path, 'rb') as f:
        return base64.b64encode(hashlib.file_digest(f, 'md5').digest()).decode() != there[1]


def walk(top, prefix):
    """(blob name, local path) for every file under top, without what macOS leaves behind."""
    for dp, dn, fn in os.walk(top):
        dn[:] = sorted(d for d in dn if not d.startswith('.'))
        for f in sorted(fn):
            if f != '.DS_Store' and not f.startswith('._') and not f.endswith('.part'):
                full = os.path.join(dp, f)
                yield prefix + os.path.relpath(full, top).replace(os.sep, '/'), full


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry-run', action='store_true', help='say what would be sent; send nothing')
    ap.add_argument('--only', default='added,unna,unpacked', help='comma-separated: added,unna,unpacked')
    ap.add_argument('--update', action='store_true', help='replace files under unna/ or added/ that have changed')
    a = ap.parse_args()
    if not os.path.exists(CONFIG):
        sys.exit('no config.json: copy example-config.json to config.json and fill it in')
    cfg = json.load(open(CONFIG))
    sources = json.load(open(os.path.join(REPO, 'sources.json')))
    data = os.path.join(REPO, 'site', 'data')
    sets = {
        'added': (list(walk(os.path.normpath(os.path.join(REPO, sources['added'])), 'added/')), False),
        'unna': (list(walk(os.path.normpath(os.path.join(REPO, sources['unna'])), 'unna/')), False),
        'unpacked': (list(walk(os.path.join(data, 'unpacked'), 'unpacked/')), True),
    }
    box = Container(cfg['container_url'], cfg['sas'])
    for key in a.only.split(','):
        files, immutable = sets[key]
        have = box.listing(key + '/')
        todo, changed = [], []
        for name, path in files:
            size = os.path.getsize(path)
            if name not in have:
                todo.append((name, path, size))
            elif not immutable and differs(path, size, have[name]):
                changed.append((name, path, size))
        if changed:
            print('%s: %d already there, but different%s' % (
                key, len(changed), '' if a.update else ' (--update to replace):'))
            for name, _, size in changed[:20]:
                print('   %s: %d here, %d there' % (name, size, have[name][0]))
            if a.update:
                todo += changed
        total = sum(s for _, _, s in todo)
        print('%s: %d files, %d to send (%.1f MB)' % (key, len(files), len(todo), total / 1e6), flush=True)
        if a.dry_run:
            for name, _, size in todo[:10]:
                print('   would send %s (%d bytes)' % (name, size))
            if len(todo) > 10:
                print('   ...')
            continue
        sent = 0
        for i, (name, path, size) in enumerate(todo, 1):
            try:
                box.put(name, path, immutable)
            except urllib.error.HTTPError as ex:
                sys.exit('%s: %s %s' % (name, ex.code, ex.read()[:300]))
            except (urllib.error.URLError, OSError) as ex:
                sys.exit('%s: %s (run again: what is sent is kept)' % (name, ex))
            sent += size
            if i % 50 == 0 or i == len(todo):
                print('   %d/%d (%.0f MB)' % (i, len(todo), sent / 1e6), flush=True)
    if not a.dry_run and cfg.get('public_host'):
        site_cfg = os.path.join(data, '..', 'config.json')
        c = json.load(open(site_cfg)) if os.path.exists(site_cfg) else {}
        if c.get('packageHost') != cfg['public_host']:
            c['packageHost'] = cfg['public_host']
            with open(site_cfg, 'w') as f:
                json.dump(c, f, indent=1)
                f.write('\n')
            print('site/config.json: packageHost = %s' % cfg['public_host'])


if __name__ == '__main__':
    main()
