#!/usr/bin/env python3
"""Check every entry's icon against its packages.

    audit_icons.py SITE_DATA_DIR

For each entry: does any of its packages hold an icon (a form part's icon or
iconPro, a book's icon), and did the catalog get one? Lists every entry whose
packages have an icon the catalog lacks (the extractor is wrong), every part
that could not be decoded, and how the rest fall back to the Newton's default
icons. Exits 1 when anything is wrong.
"""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import newtonpkg
from newtonpkg import Frame, Binary


def icon_in(part):
    """Where the part keeps an icon, or None."""
    try:
        r = part.root
    except Exception as e:
        return 'error: %s' % e
    if not isinstance(r, Frame):
        return None
    book = r.get('book')
    if isinstance(book, Frame) and isinstance(book.get('icon'), Frame):
        return 'book.icon'
    if isinstance(r.get('icon'), Frame) and isinstance(r['icon'].get('bits'), Binary):
        return 'icon'
    pro = r.get('iconPro')
    if isinstance(pro, Frame) and isinstance(pro.get('unhilited'), Frame):
        return 'iconPro'
    return None


def main():
    data = sys.argv[1]
    entries = json.load(open(os.path.join(data, 'catalog.json')))['entries']
    missing, errors, fallback = [], [], collections.Counter()
    for e in entries:
        found = []
        for pk in e['packages']:
            try:
                p = newtonpkg.Package(open(os.path.join(data, pk['download']), 'rb').read())
            except Exception as ex:
                errors.append((e['id'], pk['file'], 'package: %s' % ex))
                continue
            for part in p.parts:
                if part.type not in ('form', 'book') or part.kind != 'frames':
                    continue
                where = icon_in(part)
                if where and where.startswith('error'):
                    errors.append((e['id'], pk['file'], where))
                elif where:
                    found.append(where)
        if found and not e.get('icon'):
            missing.append((e['id'], e['title'], sorted(set(found))))
        if not e.get('icon'):
            fallback[{'book': 'book icon'}.get(e['kind'], {k: k + ' icon' for k in ('desktop', 'source', 'disc')}.get(
                e['kind'], 'page icon' if e['kind'] == 'document' else 'package icon'))
                     + ' (' + e['kind'] + ')'] += 1
    print('%d entries, %d with an icon of their own' % (len(entries), sum(1 for e in entries if e.get('icon'))))
    print('\nentries whose packages have an icon the catalog lacks: %d' % len(missing))
    for m in missing:
        print('   ', ' | '.join(map(str, m)))
    print('\nparts that could not be decoded: %d' % len(errors))
    for x in errors:
        print('   ', ' | '.join(map(str, x)))
    print('\nentries with no icon in any package, and the Newton default shown:')
    for k, n in fallback.most_common():
        print('    %5d  %s' % (n, k))
    sys.exit(1 if missing or errors else 0)


if __name__ == '__main__':
    main()
