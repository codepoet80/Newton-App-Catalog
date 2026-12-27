#!/usr/bin/env python3
"""One- or two-sentence descriptions of every entry, kept in descriptions.json.

The descriptions are written by a reader (a person, or a language model given
these batches), from what the archive says about each entry: its About or
readme document when it has one, else its packages, other documents and what
its screen showed in the emulator.

  describe.py batches DATA OUT [--size N] [--ocr ocr.tsv] [--only-missing]
      write OUT/batch-NN.json: for each entry, what is known about it
  describe.py merge OUT
      read OUT/result-NN.json ({id: {"description", "source"}}) into
      descriptions.json, keeping hand-edited ones

descriptions.json: {id: {"text": ..., "source": "about" | "files" | "title"}}
  about: from the entry's own About, readme or manual
  files: from its packages, screen and other files, no document about it
  title: from little more than its name and kind
"""
import argparse, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DESCRIPTIONS = os.path.join(HERE, '..', 'descriptions.json')
ABOUT = re.compile(r'about|read ?me|descr|intro|info|overview|manual|guide|help|doc', re.I)
EXCERPT = 2500


def excerpt(text, n=EXCERPT):
    t = re.sub(r'[ \t]+', ' ', text)
    t = re.sub(r'\n{3,}', '\n\n', t).strip()
    return t[:n] + (' …' if len(t) > n else '')


def entry_input(e, detail, developers, ocr, run):
    """What a reader needs to describe one entry."""
    docs = [d for d in detail.get('docs', []) if d.get('text')]
    own = [d for d in docs if not d.get('shared')]
    prose = [d for d in own if d['kind'] != 'source']
    about = next((d for d in prose if ABOUT.search(os.path.basename(d['file']))), None)
    primary = about or (prose[0] if prose else None)
    out = {
        'id': e['id'], 'title': e['title'], 'kind': e['kind'], 'category': '/'.join(e['category']),
        'developer': ', '.join(developers.get(s, s) for s in e.get('signatures', [])) or None,
        'packages': [{'name': p['name'], 'role': p.get('role'),
                      'parts': [x for x in (q.get('title') or q['type'] for q in p['parts'])][:4],
                      'copyright': p.get('copyright')} for p in e.get('packages', [])[:8]],
        'files': [os.path.basename(f['file']) for f in detail.get('files', [])][:20],
    }
    if primary:
        out['document'] = {'file': primary['file'], 'isAbout': primary is about, 'text': excerpt(primary['text'])}
    elif own:   # only source code: its comments often say what it is
        out['source'] = {'file': own[0]['file'], 'text': excerpt(own[0]['text'], 1200)}
    if run.get('opened') and ocr.get(e['id']):
        out['screenText'] = ocr[e['id']][:400]   # what its screen showed in the emulator
    for m in run.get('messages', []):
        out.setdefault('newtonSaid', []).append(m[:200])
    if e.get('requires'):
        out['requires'] = e['requires']
    return out


def batches(args):
    data = os.path.abspath(args.data)
    cat = json.load(open(os.path.join(data, 'catalog.json')))
    developers = cat.get('developers', {})
    ocr = {}
    if args.ocr and os.path.exists(args.ocr):
        for line in open(args.ocr, encoding='utf-8'):
            name, _, text = line.rstrip('\n').partition('\t')
            ocr[name[:-4]] = text
    have = json.load(open(DESCRIPTIONS)) if os.path.exists(DESCRIPTIONS) else {}
    runs_path = os.path.join(data, 'emulator.json')
    runs = json.load(open(runs_path)) if os.path.exists(runs_path) else {}
    items = []
    for e in cat['entries']:
        if args.only_missing and e['id'] in have:
            continue
        path = os.path.join(data, 'entries', e['id'] + '.json')
        detail = json.load(open(path)) if os.path.exists(path) else {}
        items.append(entry_input(e, detail, developers, ocr, runs.get(e['id'], {})))
    os.makedirs(args.out, exist_ok=True)
    n = 0
    for i in range(0, len(items), args.size):
        with open(os.path.join(args.out, 'batch-%02d.json' % n), 'w') as f:
            json.dump(items[i:i + args.size], f, indent=1, ensure_ascii=False)
        n += 1
    print('%d entries in %d batches of up to %d' % (len(items), n, args.size))


def merge(args):
    have = json.load(open(DESCRIPTIONS)) if os.path.exists(DESCRIPTIONS) else {}
    added = 0
    for path in sorted(glob.glob(os.path.join(args.out, 'result-*.json'))):
        for eid, r in json.load(open(path)).items():
            if have.get(eid, {}).get('source') == 'hand':
                continue   # edited by hand: keep
            text = ' '.join((r.get('description') or '').split())
            if text:
                have[eid] = {'text': text, 'source': r.get('source', 'files')}
                added += 1
    with open(DESCRIPTIONS, 'w') as f:
        json.dump(dict(sorted(have.items())), f, indent=1, ensure_ascii=False)
    print('%d descriptions merged; %d in descriptions.json' % (added, len(have)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('batches')
    b.add_argument('data'); b.add_argument('out')
    b.add_argument('--size', type=int, default=130)
    b.add_argument('--ocr')
    b.add_argument('--only-missing', action='store_true')
    m = sub.add_parser('merge')
    m.add_argument('out')
    a = ap.parse_args()
    batches(a) if a.cmd == 'batches' else merge(a)


if __name__ == '__main__':
    main()
