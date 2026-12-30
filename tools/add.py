#!/usr/bin/env python3
"""Add software to the catalog that is not in UNNA.

  add.py SOURCE CATEGORY --source "where this copy came from" [--name NAME]
         [--force] [--no-run]

SOURCE is a folder (a package with its readme and other files) or a single
file. It is copied, without Finder's dot files, to the additions tree named in
sources.json, as CATEGORY/NAME (NAME defaults to SOURCE's name), laid out the
way UNNA is: games/ColumbosMysteryCapers, development/tools/PackageDumper...
additions.json records the date and the --source note, which the entry page
shows in place of UNNA's links.

Before copying, each package is checked against the catalog: a file already
in it stops the add (unless --force). After extracting, the same app in
another entry is pointed out, as it may be another version of it.

Then, unless --no-run, it runs extract.py and screenshots.py for the new
entry, and prints what describe.py needs: a description is written by hand
(descriptions.json, "source": "hand") or by a describe batch.

Curated fields (title, kind, compat, requires, note) go in curated.json under
the entry id, as for any entry.
"""
import argparse, datetime, hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def slug(path):
    return re.sub(r'[^a-z0-9]+', '-', path.lower()).strip('-')


def files_of(src):
    if os.path.isfile(src):
        yield src, os.path.basename(src)
        return
    for root, dirs, names in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for n in sorted(names):
            if not n.startswith('.'):
                f = os.path.join(root, n)
                yield f, os.path.relpath(f, src)


def is_package(data):
    return data[:8] in (b'package0', b'package1', b'package2')


def check(src, catalog):
    """Package files already in the catalog: [(file, entry ids)]."""
    by_sha = {}
    for e in catalog['entries']:
        for p in e['packages']:
            by_sha.setdefault(p['sha1'], []).append(e['id'])
    found = []
    for f, rel in files_of(src):
        data = open(f, 'rb').read()
        if is_package(data) and hashlib.sha1(data).hexdigest() in by_sha:
            found.append((rel, by_sha[hashlib.sha1(data).hexdigest()]))
    return found


def same_apps(catalog, ids):
    """Other entries with an app of the new entries: maybe other versions."""
    new = [e for e in catalog['entries'] if e['id'] in ids]
    for e in new:
        for o in catalog['entries']:
            if o['id'] not in ids:
                shared = set(e.get('appSymbols', [])) & set(o.get('appSymbols', []))
                if shared:
                    print('%s shares the app %s with %s: another version?' % (e['id'], ', '.join(sorted(shared)), o['id']))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source')
    ap.add_argument('category', help='as in UNNA: games, applications/financial, development/tools...')
    ap.add_argument('--source', dest='note', required=True, help='where this copy came from')
    ap.add_argument('--name', help='folder name (default: the source\'s name)')
    ap.add_argument('--force', action='store_true', help='add even if a package is already in the catalog')
    ap.add_argument('--no-run', action='store_true', help='only copy and record; do not run extract and screenshots')
    a = ap.parse_args()

    src = os.path.abspath(a.source)
    sources = json.load(open(os.path.join(REPO, 'sources.json')))
    tree = os.path.normpath(os.path.join(REPO, sources['added']))
    base = os.path.basename(src.rstrip('/'))
    name = a.name or (os.path.splitext(base)[0] if os.path.isfile(src) else base)
    path = '%s/%s' % (a.category.strip('/'), name)
    dest = os.path.join(tree, path)

    catalog = json.load(open(os.path.join(REPO, 'site', 'data', 'catalog.json')))
    found = check(src, catalog)
    for rel, ids in found:
        print('%s is already in the catalog, in %s' % (rel, ', '.join(ids)))
    if found and not a.force:
        sys.exit('nothing added (--force to add anyway)')
    if os.path.exists(dest) and os.path.realpath(dest) != os.path.realpath(src):
        sys.exit('%s exists already' % dest)

    if os.path.realpath(dest) != os.path.realpath(src):
        for f, rel in files_of(src):
            os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
            shutil.copy2(f, os.path.join(dest, rel))
    add_path = os.path.join(REPO, 'additions.json')
    additions = json.load(open(add_path)) if os.path.exists(add_path) else {}
    additions[path] = {'added': datetime.date.today().isoformat(), 'source': a.note}
    with open(add_path, 'w') as f:
        json.dump(dict(sorted(additions.items())), f, indent=1, ensure_ascii=False)
        f.write('\n')
    eid = slug(path)
    print('added %s as %s (entry %s)' % (src, path, eid))
    if a.no_run:
        return
    py = sys.executable
    subprocess.check_call([py, os.path.join(HERE, 'extract.py')])
    catalog = json.load(open(os.path.join(REPO, 'site', 'data', 'catalog.json')))
    ids = [e['id'] for e in catalog['entries'] if e.get('path') == path or e['path'].startswith(path + '/')]
    if not ids:
        sys.exit('extract.py made no entry of %s' % path)
    same_apps(catalog, ids)
    kinds = sorted({e['kind'] for e in catalog['entries']} - {'document', 'desktop', 'source', 'disc'})
    subprocess.call([py, os.path.join(HERE, 'screenshots.py'), os.path.join(REPO, 'site', 'data'),
                     '--kinds', ','.join(kinds), '--only'] + ids)
    desc = json.load(open(os.path.join(REPO, 'descriptions.json')))
    for i in ids:
        if i not in desc:
            print('%s has no description: add one to descriptions.json ("source": "hand"), or run '
                  'describe.py batches --only-missing' % i)


if __name__ == '__main__':
    main()
