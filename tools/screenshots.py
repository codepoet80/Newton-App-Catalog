#!/usr/bin/env python3
"""Run each application of the catalog in Einstein and take a screenshot.

    screenshots.py SITE_DATA_DIR [--workers N] [--only ID ...] [--redo]

For every application entry: start a headless emulator from the
headless-base state (a Newton just past its setup), install the entry's
packages, open the app, wait, take a screenshot, quit. Several emulators run
at once, each in its own folder. Results go to SITE_DATA_DIR/emulator.json
(merged by the site) and SITE_DATA_DIR/screenshots/<id>.png.

Needs Newton-Toolkit/Tools/emu.py (EMU_PY) and a headless-base state
(BASE_STATE, default ~/Projects/Newton/emu/states/headless-base.state).
"""
import argparse, datetime, json, re, os, shutil, subprocess, sys, threading, time, queue, hashlib
import pngpack

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.abspath(os.path.join(HERE, '..', '..'))
EMU_PY = os.environ.get('EMU_PY', os.path.join(WORKSPACE, 'Newton-Toolkit', 'Tools', 'emu.py'))
BASE_STATE = os.environ.get('BASE_STATE', os.path.join(WORKSPACE, 'emu', 'states', 'headless-base.state'))
RUNS = os.environ.get('RUNS', os.path.join(WORKSPACE, 'Newton-App-Catalog', '.runs'))
WAIT_AFTER_OPEN = 3.0


# Einstein with einstein-owner-name.patch, made by build_einstein.sh
LOCAL_EINSTEIN = os.path.join(WORKSPACE, 'Newton-App-Catalog', '.einstein', 'build', 'headless', 'Einstein')
EINSTEIN = os.environ.get('EINSTEIN', LOCAL_EINSTEIN)


def check_einstein():
    """An Einstein without the patch would put the name of the person running
    this in the screenshots, so stop."""
    try:
        with open(EINSTEIN, 'rb') as f:
            if b'EINSTEIN_OWNER_NAME' in f.read():
                return
    except OSError:
        pass
    sys.exit('%s is missing or lacks the owner name patch: run tools/build_einstein.sh' % EINSTEIN)


def emu(home, *args, timeout=150):
    # the Newton's owner is "Newton User", never the person running this
    env = dict(os.environ, EMU_HOME=home, EINSTEIN_OWNER_NAME='Newton User', EINSTEIN=EINSTEIN)
    r = subprocess.run([sys.executable, EMU_PY] + list(args), env=env, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr).strip()


def main_symbol(entry):
    """The app symbol of the part titled like the entry."""
    for pk in entry['packages']:
        for p in pk['parts']:
            if p.get('app') and p.get('title') == entry['title']:
                return p['app']
    # else the main package's app, before a registration helper's or a sampler's
    for pk in entry['packages']:
        for p in pk['parts']:
            if p.get('app') and pk.get('role') == 'main':
                return p['app']
    syms = entry.get('appSymbols') or []
    return syms[0] if syms else None


def package_of(entry, sym):
    """The package with this app: of two (languages, versions), the main one."""
    found = [pk for pk in entry['packages'] if any(p.get('app') == sym for p in pk['parts'])]
    return next((pk for pk in found if pk.get('role') == 'main'), found[0] if found else None)


def clock_for(entry):
    """A few days after the newest package was built: demos and betas often
    stop working some weeks after that, and the emulator's clock says today."""
    dates = [pk['created'][:10] for pk in entry['packages'] if pk.get('created') and '1992' <= pk['created'][:4] <= '2012']
    if not dates:
        return '1998-06-01'
    d = datetime.date.fromisoformat(max(dates)) + datetime.timedelta(days=3)
    return d.isoformat()


def ns_symbol(sym):
    return '|' + sym.replace('|', '\\|') + '|'


def take_shot(entry, data_dir, home, blank_hash, result):
    shot = os.path.join(data_dir, 'screenshots', entry['id'] + '.png')
    code, out = emu(home, 'shot', shot, timeout=30)
    if code == 0 and os.path.exists(shot):
        h = hashlib.sha1(open(shot, 'rb').read()).hexdigest()
        if h == blank_hash:
            os.remove(shot)
            result['blank'] = True
        else:
            pngpack.pack(shot)
            result['screenshot'] = 'screenshots/%s.png' % entry['id']


def book_package(entry):
    """The edition that fills the MessagePad 2000's screen best."""
    best, area = None, -1
    for pk in entry['packages']:
        for p in pk['parts']:
            if not p.get('isbn'):
                continue
            w, h = p.get('viewSize') or (240, 336)
            a = w * h if w <= 320 and h <= 480 else 0
            if a > area:
                best, area = (pk, p['isbn']), a
    return best


def install_time(pk):
    """Seconds to allow an install: big books take minutes on a busy host."""
    return 60 + pk['size'] // 8000


def run_book(entry, data_dir, home, result):
    found = book_package(entry)
    if not found:
        result['error'] = 'no ISBN'
        return result
    pk, isbn = found
    result['isbn'] = isbn
    t = install_time(pk)
    code, out = emu(home, 'install', os.path.join(data_dir, pk['download']), '--timeout', str(t), timeout=t + 60)
    if code:
        result['installErrors'] = [{'package': pk['name'], 'error': clean(out)}]
        return result
    result['installed'] = [pk['name']]
    code, out = emu(home, 'ns', 'OpenBook(%s)' % json.dumps(isbn), '--timeout', '30', timeout=60)
    result['open'] = out.splitlines()[-1] if out else ''
    time.sleep(WAIT_AFTER_OPEN)
    code, out = emu(home, 'ns', 'Visible(GetRoot().copperfield)', '--timeout', '20', timeout=40)
    result['opened'] = bool(out) and out.splitlines()[-1] == 'true'
    return result


VIEWS_NS = os.path.join(HERE, 'views.ns')
# buttons to press in a dialog, best first: the ones that go on without
# changing anything
DIALOG_BUTTONS = [r'not yet', r'later', r'evaluat', r'try', r'skip', r'continue', r'demo',
                  r'^ok$', r'^okay$', r'done', r'close', r'^yes$', r'cancel', r'^no$', r'\[x\]']
NAG_BUTTONS = re.compile(r'not yet|later|evaluat|continue|unregistered|demo', re.I)


def unchanged_screen(path):
    """The screen is still the empty NotePad the emulator starts on: nothing
    there is worth showing. An untouched NotePad's page is dark in 0.94% of
    its pixels; any window, alert or backdrop changes that."""
    from pngread import read_gray
    try:
        rows = read_gray(path)
    except (OSError, ValueError):
        return False
    body = [v for r in rows[45:405] for v in r]
    return len(rows) == 480 and abs(sum(1 for v in body if v < 128) / float(len(body)) - 0.0094) < 0.0005


def mark_unchanged(r, data_dir):
    if not r.get('opened') and r.get('screenshot'):
        if unchanged_screen(os.path.join(data_dir, r['screenshot'])):
            r['unchangedScreen'] = True
        else:
            r.pop('unchangedScreen', None)
            if r.get('open') == 'true' and not r.get('messages'):
                # it said it was visible and the screen changed: it opened,
                # in a window the view walk does not find
                r['opened'], r['openedBy'] = True, 'screen'


def clean(text):
    """Error text for emulator.json: no local paths, no tracebacks."""
    text = text.replace(os.path.expanduser('~'), '~')
    if 'Traceback' in text:
        text = text.strip().splitlines()[-1]
    return text[-300:]


def ns_unescape(s):
    """A NewtonScript string as printed back to text: \\u starts and ends a
    run of 4-digit hex characters; \\" and \\\\ are a quote and a backslash."""
    def run(m):
        h = m.group(1)
        return ''.join(chr(int(h[k:k + 4], 16)) for k in range(0, len(h) - 3, 4))
    s = re.sub(r'\\u((?:[0-9A-Fa-f]{4})+)(?:\\u)?', run, s)
    return s.replace('\\"', '"').replace('\\\\', '\\')


def screen_views(home):
    """[(symbol, box, [(label, box)], [text])]: the windows on the screen
    besides the Notes and the button bar, with their labeled buttons and the
    text they show."""
    code, out = emu(home, 'nsfile', VIEWS_NS, '--timeout', '20', timeout=40)
    line = out.strip().splitlines()[-1] if out.strip() else ''
    if code or not line.startswith('"'):
        return []
    windows = []
    for item in line.strip('"').split('^'):
        f = item.split('~')
        if f[0] == 'T' and len(f) == 2 and windows:
            windows[-1][3].append(ns_unescape(f[1]).strip())
            continue
        if len(f) != 6:
            continue
        try:
            box = tuple(int(x) for x in f[2:])
        except ValueError:
            continue
        if f[0] == 'W':
            windows.append((f[1].strip('|'), box, [], []))
        elif f[0] == 'B' and windows:
            windows[-1][2].append((f[1], box))
    return windows


def tap_box(home, box):
    l, t, r, b = box
    emu(home, 'tap', str((l + r) // 2), str((t + b) // 2), '--delay', '1.5', timeout=30)


IGNORED_TEXT = re.compile(r'^(installing package|unfiled|\d+:\d+|newton$)', re.I)


# what an alert says, as opposed to an app's own screen (a calculator's keys)
ALERT_TEXT = re.compile(r"\b(please|cannot|can.?t|not installed|not present|requires?|required|sorry|error|must|"
                        r"expired?|would you|want to|install(ed)?|upgrade|not found|only works|too small|no evidence|"
                        r"isn.?t|demo|unable|thank(s| you)|need(s)? to|not work|won.?t|continue\?|designed for)\b", re.I)


def keep_messages(messages, texts):
    """What an alert said, once each: compatibility notes for the catalog."""
    msg = ' '.join(t for t in texts if t and not IGNORED_TEXT.search(t))
    if msg and ALERT_TEXT.search(msg) and msg not in messages:
        messages.append(msg)


def app_window(box, texts):
    """A window with no appSymbol that is an app's, not an alert: Newton 1.x
    apps often leave appSymbol out. Alerts are small or say alert-like things;
    this is over a third of the screen and says none of them."""
    try:
        l, t, r, b = [int(v) for v in box]
    except (TypeError, ValueError):
        return False
    return (r - l) * (b - t) > 320 * 480 / 3 and not any(ALERT_TEXT.search(x) for x in texts)


def dismiss(home, sym, rounds=3, messages=None):
    """Press through dialogs: in every window that is not the app, the best
    button of DIALOG_BUTTONS; in the app, a registration nag's 'Not yet'.
    What the dialogs said goes into messages. Returns what was pressed."""
    pressed = []
    for _ in range(rounds):
        acted = False
        for wsym, wbox, buttons, texts in screen_views(home):
            if wsym == '?' and messages is not None:   # an alert, not an app's window
                keep_messages(messages, texts)
            if wsym == '?' and app_window(wbox, texts):
                continue   # an old app's own window, which has no appSymbol: leave it open
            if wsym == sym:
                nag = [b for b in buttons if NAG_BUTTONS.search(b[0])]
                if nag and len(pressed) < 6:
                    tap_box(home, nag[0][1])
                    pressed.append(nag[0][0])
                    acted = True
                continue
            for pattern in DIALOG_BUTTONS:
                hit = [b for b in buttons if re.search(pattern, b[0], re.I)]
                if hit:
                    tap_box(home, hit[0][1])
                    pressed.append(hit[0][0])
                    acted = True
                    break
        if not acted:
            break
    return pressed


# the packages that go with an app, installed with it on the second try: not
# registration helpers, removers, installers or manuals
TOGETHER_ROLES = ('runtime', 'part', 'font')
MISSING = re.compile(r"not installed|cannot find|can.?t find|not present|must be installed|needs? to be installed|"
                     r"no \w+( \w+)? (are |is )?installed|install at least|please install|not found", re.I)


def companions(entry, main):
    """The entry's other packages to install with main, one of each name."""
    seen, out = {main['name']}, []
    for pk in entry['packages']:
        if pk.get('role') in TOGETHER_ROLES and pk['name'] not in seen and not pk.get('damaged'):
            seen.add(pk['name'])
            out.append(pk)
    return out


def attempt(entry, data_dir, home, blank_hash, sym, clock, together=False):
    result = {}
    if clock:
        result['clock'] = clock
    args = ['start', '--timeout', '60'] + (['--clock', clock] if clock else [])
    code, out = emu(home, *args)
    if code:
        result['error'] = 'start: ' + clean(out)
        return result
    if entry['kind'] not in ('application', 'book'):
        return run_install(entry, data_dir, home, result)
    if entry['kind'] == 'book':
        run_book(entry, data_dir, home, result)
        take_shot(entry, data_dir, home, blank_hash, result)
        return result
    main = sym and package_of(entry, sym)
    if not main:
        result['error'] = 'no app to open'
        return result
    messages = []
    if together:
        result['installedWith'] = []
        for pk in companions(entry, main):
            t = install_time(pk)
            code, out = emu(home, 'install', os.path.join(data_dir, pk['download']), '--timeout', str(t), timeout=t + 60)
            time.sleep(1)
            dismiss(home, None)
            if code == 0:
                result['installedWith'].append(pk['name'])
    t = install_time(main)
    code, out = emu(home, 'install', os.path.join(data_dir, main['download']), '--timeout', str(t), timeout=t + 60)
    if code:
        result['installErrors'] = [{'package': main['name'], 'error': clean(out)}]
        for w in screen_views(home):
            if w[0] == '?':
                keep_messages(messages, w[3])
        if messages:
            result['messages'] = messages
        return result
    result['installed'] = [main['name']]
    time.sleep(1)
    pressed = dismiss(home, sym, messages=messages)
    opener = 'local v := GetRoot().%s; if v then begin v:Open(); Visible(v) end else \'notInstalled' % ns_symbol(sym)
    code, out = emu(home, 'ns', opener, '--timeout', '30', timeout=60)
    result['open'] = clean(out.splitlines()[-1]) if out else ''
    time.sleep(WAIT_AFTER_OPEN)
    pressed += dismiss(home, sym, messages=messages)
    views = screen_views(home)
    if not any(w[0] == sym for w in views):
        # a dialog may have kept it from opening: once more
        emu(home, 'ns', opener, '--timeout', '30', timeout=60)
        time.sleep(2)
        pressed += dismiss(home, sym, messages=messages)
        views = screen_views(home)
    if pressed:
        result['pressed'] = pressed
    if messages:
        result['messages'] = messages
    result['windows'] = [w[0] for w in views]
    result['opened'] = bool(views)
    result['openedAs'] = sym if any(w[0] == sym for w in views) else (views[0][0] if views else None)
    take_shot(entry, data_dir, home, blank_hash, result)
    return result


MAX_INSTALLS = 4


def run_install(entry, data_dir, home, result):
    """Extensions, drivers, fonts and the like have nothing to open: install
    each package (newest first) and keep what the Newton said about it, such
    as a refusal."""
    pkgs = sorted(entry['packages'], key=lambda p: p.get('created') or '', reverse=True)[:MAX_INSTALLS]
    installs, messages = [], []
    for pk in pkgs:
        t = install_time(pk)
        code, out = emu(home, 'install', os.path.join(data_dir, pk['download']), '--timeout', str(t), timeout=t + 60)
        time.sleep(1)
        said = []
        for w in screen_views(home):
            if w[0] == '?':
                keep_messages(said, w[3])
        dismiss(home, None)
        rec = {'package': pk['name'], 'installed': code == 0}
        if said:
            rec['messages'] = said
            for m in said:
                if m not in messages:
                    messages.append(m)
        if code:
            rec['error'] = clean(out)
        installs.append(rec)
    result['installs'] = installs
    result['installed'] = [r['package'] for r in installs if r['installed']]
    if messages:
        result['messages'] = messages
    return result


def stop(home):
    emu(home, 'stop', timeout=60)
    # a stuck emulator: make sure it is gone
    pidfile = os.path.join(home, 'einstein.pid')
    if os.path.exists(pidfile):
        try:
            os.kill(int(open(pidfile).read()), 9)
        except (OSError, ValueError):
            pass
        os.remove(pidfile)


def run_entry(entry, data_dir, home, blank_hash):
    """Today's date first; if it does not open, again with the clock a few days
    after the package was built (demos that expired)."""
    base = {'id': entry['id'], 'when': time.strftime('%Y-%m-%d'), 'rom': '717006 (MessagePad 2000, Newton 2.1)'}
    sym = main_symbol(entry) if entry['kind'] != 'book' else None
    if sym:
        base['app'] = sym
    result = {}
    # alone today; with its companion packages if it did not open or said
    # something is missing; then those again with a clock from its own time
    tries = [(None, False), (None, True), (clock_for(entry), True)]
    for n, (clock, together) in enumerate(tries):
        if together and not (sym and entry['kind'] == 'application'):
            break
        main = package_of(entry, sym)
        if together and main and not companions(entry, main) and clock is None:
            continue   # nothing to add: go on to the clock
        try:
            r = attempt(entry, data_dir, home, blank_hash, sym, clock, together)
        except subprocess.TimeoutExpired as e:
            r = {'error': 'timeout: %s' % ' '.join(e.cmd[2:4])}
        finally:
            stop(home)
        missing = any(MISSING.search(m) for m in r.get('messages', []))
        if n == 0 or r.get('opened') and not missing or not result.get('opened'):
            result = r   # keep the best try: one that opened, else the latest
        if result.get('opened') and not missing:
            break
        if entry['kind'] != 'application' or r.get('installErrors') or r.get('error') == 'no app to open':
            break
    base.update(result)
    return base


def prepare_home(n):
    home = os.path.join(RUNS, 'worker%d' % n)
    os.makedirs(os.path.join(home, 'states'), exist_ok=True)
    shutil.copy(BASE_STATE, os.path.join(home, 'states', 'headless-base.state'))
    return home


def blank_screen_hash(home, data_dir):
    """The screen of the base state: an app that shows nothing leaves it so."""
    emu(home, 'start', '--timeout', '60')
    shot = os.path.join(home, 'blank.png')
    time.sleep(WAIT_AFTER_OPEN)
    emu(home, 'shot', shot)
    emu(home, 'stop')
    return hashlib.sha1(open(shot, 'rb').read()).hexdigest() if os.path.exists(shot) else None


def status(r):
    """One word or so on a result, for the progress lines."""
    if 'installs' in r:
        n = sum(1 for i in r['installs'] if i['installed'])
        said = (' - ' + r['messages'][0][:60]) if r.get('messages') else ''
        return '%d of %d installed%s' % (n, len(r['installs']), said)
    return 'ok' if r.get('opened') else r.get('error') or r.get('open') or 'not opened'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--redo', action='store_true')
    ap.add_argument('--failed', action='store_true', help='run again the apps that did not open')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--kinds', default='application', help='comma-separated: application,book')
    a = ap.parse_args()
    data_dir = os.path.abspath(a.data)
    catalog = json.load(open(os.path.join(data_dir, 'catalog.json')))
    results_path = os.path.join(data_dir, 'emulator.json')
    results = json.load(open(results_path)) if os.path.exists(results_path) else {}
    os.makedirs(os.path.join(data_dir, 'screenshots'), exist_ok=True)
    ap_kinds = a.kinds.split(',')
    todo = [e for e in catalog['entries'] if e['kind'] in ap_kinds and e.get('packages')]
    if a.only:
        todo = [e for e in todo if e['id'] in a.only]
    if a.failed:
        todo = [e for e in todo if e['id'] in results and not results[e['id']].get('opened')
                and e['kind'] in ('application', 'book')]
    elif not a.redo:
        todo = [e for e in todo if e['id'] not in results]
    if a.limit:
        todo = todo[:a.limit]
    check_einstein()
    print('%d apps to run with %d emulators' % (len(todo), a.workers), flush=True)
    homes = [prepare_home(n) for n in range(a.workers)]
    blank = blank_screen_hash(homes[0], data_dir)
    work = queue.Queue()
    for e in todo:
        work.put(e)
    lock = threading.Lock()
    done = [0]

    def worker(home):
        while True:
            try:
                e = work.get_nowait()
            except queue.Empty:
                return
            try:
                r = run_entry(e, data_dir, home, blank)
            except Exception as ex:   # one bad entry must not stop this worker
                stop(home)
                r = {'id': e['id'], 'error': clean('%s: %s' % (type(ex).__name__, ex))}
            mark_unchanged(r, data_dir)
            with lock:
                results[e['id']] = r
                done[0] += 1
                if done[0] % 10 == 0 or done[0] == len(todo):
                    json.dump(results, open(results_path + '.tmp', 'w'), indent=1)
                    os.replace(results_path + '.tmp', results_path)
                print('%4d/%d %-50s %s' % (done[0], len(todo), e['title'][:50],
                      status(r)), flush=True)

    threads = [threading.Thread(target=worker, args=(h,)) for h in homes]
    for t in threads: t.start()
    for t in threads: t.join()
    json.dump(results, open(results_path, 'w'), indent=1)
    runs = [r for r in results.values() if 'installs' not in r]
    installs = [r for r in results.values() if 'installs' in r]
    print('finished: %d of %d apps and books opened; %d of %d other packages installed' % (
        sum(1 for r in runs if r.get('opened')), len(runs),
        sum(1 for r in installs if r.get('installed')), len(installs)))


if __name__ == '__main__':
    main()
