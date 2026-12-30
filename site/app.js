/* Newton-App-Catalog: a static browser for data/catalog.json. */
(function () {
  'use strict';

  var UNNA = 'http://www.unna.org/';
  // A capable browser lists everything that matches at once; a small or old
  // one (a phone saving data, an old machine, someday a Newton) gets pages.
  function capable() {
    try {
      var c = navigator.connection;
      if (c && (c.saveData || /(^|-)2g$/.test(c.effectiveType || ''))) return false;
      if (navigator.deviceMemory && navigator.deviceMemory < 4) return false;
      if (navigator.hardwareConcurrency && navigator.hardwareConcurrency < 4) return false;
      return 'IntersectionObserver' in window && 'loading' in HTMLImageElement.prototype &&
        !!(window.CSS && CSS.supports && CSS.supports('content-visibility', 'auto'));
    } catch (err) { return false; }
  }
  var PAGE = capable() ? Infinity : 120;
  var DEVICES = {
    mp100: 'MessagePad 100–130 (1.x)',
    mp120_20: 'MessagePad 120/130 (2.0)',
    mp2000: 'MessagePad 2000/2100',
    emate: 'eMate 300'
  };
  var KINDS = {
    application: 'Application', book: 'Book', extension: 'Extension', driver: 'Driver',
    font: 'Font', dictionary: 'Dictionary', data: 'Data', document: 'Document',
    desktop: 'Desktop software', source: 'Source code', disc: 'Disk or CD', other: 'Other'
  };

  // config.json: packageHost, the base URL the packages are served from (Azure);
  // without one they come from data/ next to the site
  var config = {};
  var home = {};   // home.json: the home page's text and lists
  var entries = [];
  var byId = {};
  var bySha = {}, bySig = {}, developers = {};
  var ROLES = { registration: 'registration helper', remover: 'remover', unlocker: 'unlocker', runtime: 'runtime',
    installer: 'installer', manual: 'manual', font: 'font', part: 'part', alt: 'alt' };

  function entryLink(x) { return '<a href="#/app/' + encodeURIComponent(x.id) + '">' + esc(x.title) + '</a>'; }

  // Links to entries, the first few by name and the rest as a count.
  function linkList(list, max, moreHref) {
    max = max || 8;
    var h = list.slice(0, max).map(entryLink).join(', ');
    if (list.length <= max) return h;
    var more = (list.length - max) + ' more';
    return h + ' and ' + (moreHref ? '<a href="' + moreHref + '">' + more + '</a>' : more);
  }

  function developerLink(sig) {
    if (!developers[sig]) return esc(sig);
    return '<a href="#/dev/' + encodeURIComponent(sig) + '">' + esc(developers[sig]) + '</a>';
  }

  // On a search, the package that matched when the title did not.
  function matchedPackage(e) {
    var q = ($('q').value || '').trim().toLowerCase();
    if (!q || e.title.toLowerCase().indexOf(q) >= 0) return null;
    var inc = $('includes').value;
    return (e.packages || []).filter(function (p) {
      return (inc ? p.role === inc : p.name.toLowerCase().indexOf(q) >= 0) && p.role !== 'main';
    })[0] || null;
  }

  function tileHTML(e) {
    var m = matchedPackage(e);
    return '<a class="tile" href="#/app/' + encodeURIComponent(e.id) + '">' + iconHTML(e) +
      '<div class="title">' + esc(e.title) + (e.firstPublished >= 2026 ? ' <span class="added" title="First published in ' + esc(e.firstPublished) + '">new</span>' : '') + '</div>' +
      (m ? '<div class="matched">includes ' + esc(m.name) + (m.role && m.role !== 'part' ? ' (' + esc(ROLES[m.role] || m.role) + ')' : '') + '</div>' : '') +
      '<div class="sub">' + esc(KINDS[e.kind] || e.kind) + (e.compat && e.compat.minOS ? ' · ' + esc(e.compat.minOS) + '+' : '') +
      (e.compat && e.compat.tested ? ' · <span title="' + (e.run && e.run.opened ? 'Opened in the emulator' : 'Opened on a real Newton') + '">&#10003;</span>' : '') + '</div></a>';
  }
  var shown = PAGE;
  var $ = function (id) { return document.getElementById(id); };

  // a note is plain text, except that [words](http://...) is a link
  function noteHTML(s) {
    return esc(s).replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // without an icon of its own, the one the Newton draws for it in Extras:
  // an open book for a book, a package for anything else. What is not for the
  // Newton itself gets a picture of what it is
  var DEFAULT_ICONS = { book: 'icons/book.png', document: 'icons/document.svg',
    desktop: 'icons/desktop.svg', source: 'icons/source.svg', disc: 'icons/disc.svg' };

  function iconHTML(e, cls) {
    if (e.icon) return '<img class="icon ' + (cls || '') + '" src="data/' + esc(e.icon) + '" alt="" loading="lazy" decoding="async">';
    var src = DEFAULT_ICONS[e.kind] || 'icons/package.png';
    var title = e.kind === 'document' ? 'Documents only' : e.kind in DEFAULT_ICONS && e.kind !== 'book' ? KINDS[e.kind] : 'No icon of its own: the Newton shows this one';
    return '<img class="icon default ' + (cls || '') + '" src="' + src + '" alt="" title="' + title + '" loading="lazy">';
  }

  function categoryName(e) { return e.category.join(' / '); }

  function haystack(e) {
    if (!e._hay) {
      e._hay = [e.title, e.folder, e.path, e.summary, e.curatedDescription, e.description, (e.appSymbols || []).join(' '),
        (e.packages || []).map(function (p) { return p.name + ' ' + (p.copyright || ''); }).join(' ')
      ].join(' ').toLowerCase();
    }
    return e._hay;
  }

  // Filters for finding entries that need a hand: [key, label, test].
  function runnable(e) { return (e.kind === 'application' || e.kind === 'book') && e.packages && e.packages.length; }
  var CURATION_LIST = [
    ['noIcon', 'No icon (Newton default shown)', function (e) { return !e.icon; }],
    ['sharedIcon', 'Icon shared by 10+ entries', function (e) { return e.icon && e.genericIcon; }],
    ['noScreenshot', 'No screenshot', function (e) { return runnable(e) && !(e.screenshots && e.screenshots.length); }],
    ['noRun', 'Does not open in the emulator', function (e) { return runnable(e) && e.run && !e.run.opened; }],
    ['notTried', 'Not tried in the emulator', function (e) { return runnable(e) && !e.run; }],
    ['installFailed', 'Did not install', function (e) {
      return e.run && ((e.run.installErrors && e.run.installErrors.length) ||
        (e.run.installs || []).some(function (i) { return !i.installed; }));
    }],
    ['messages', 'Said something when installed or opened', function (e) { return e.run && e.run.messages && e.run.messages.length; }],
    ['damaged', 'Damaged in the archive', function (e) { return (e.packages || []).some(function (p) { return p.damaged; }); }],
    ['noDescription', 'No description', function (e) { return !e.summary && !e.curatedDescription; }],
    ['noCompat', 'Compatibility unknown', function (e) { return e.packages && e.packages.length && !e.compat; }],
    ['curated', 'Already curated', function (e) { return e.curated && e.curated.length; }]
  ];
  var CURATION = {};
  CURATION_LIST.forEach(function (c) { CURATION[c[0]] = { label: c[1], test: c[2] }; });

  function filtered() {
    var q = $('q').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var device = $('device').value, kind = $('kind').value, cat = $('category').value;
    var cur = CURATION[$('curation').value], inc = $('includes').value, origin = $('origin').value;
    return entries.filter(function (e) {
      if (origin && (e.origin || 'unna') !== origin) return false;
      if (kind && e.kind !== kind) return false;
      if (cat && e.category[0] !== cat && (e.alsoIn || []).indexOf(cat) < 0) return false;
      if (device && !(e.compat && e.compat[device])) return false;
      if (cur && !cur.test(e)) return false;
      if (inc && !(e.packages || []).some(function (p) { return p.role === inc; })) return false;
      var h = haystack(e);
      for (var i = 0; i < q.length; i++) if (h.indexOf(q[i]) < 0) return false;
      return true;
    });
  }

  function renderList() {
    var list = filtered();
    $('count').textContent = list.length + ' of ' + entries.length;
    var html = list.slice(0, shown).map(tileHTML).join('');
    if (list.length > shown) html += '<button class="more" id="more">Show more</button>';
    $('list').innerHTML = html;
    if ($('more')) $('more').onclick = function () { shown += PAGE; renderList(); };
  }

  function badge(on, label, tested) {
    return '<span class="badge ' + (tested ? 'tested' : on ? 'yes' : 'no') + '">' + esc(label) + '</span>';
  }

  function version(p) {
    // release: from the folder's name, where one entry holds several versions
    return p.release || (p.version ? String(p.version) : '');
  }

  function downloadLink(e, p) {
    if (p.download) return '<a href="' + esc(fileURL(p.download)) + '" download>' + esc(p.file.split('/').pop()) + '</a>';
    return esc(p.file);
  }

  // what UNNA has filed elsewhere than the 2006 copy, or this catalog, has it
  var MOVED = {
    'books/Entertainment/AltTvMst3kEpisodeGuide/': 'books/Entertainment/MST3kEpisodes/',
    'games/Puzzle/Puzzle.pkg': 'games/Puzzle/Puzzle/Puzzle.pkg',
    'games/Puzzle/readme.txt': 'games/Puzzle/Puzzle/readme.txt',
    'graphics/NewtonRoger/': 'graphics/',
    'macos/Packager/': 'macos/',
    'unix/Get4KDEAddressbook/': 'unix/',
    'utilites/names_enhancements/AffiliatePlus/': 'utilites/names_enhancements/AffiliatePlus1.1/',
    'utilites/names_enhancements/URLHelper/': 'utilites/names_enhancements/URLHelper1.0/',
    'utilites/patches/nobday.pkg': 'utilites/patches/NoBdayPartyUtility/nobday.pkg',
    'utilites/system_enhancements/Extra-Extras/': 'utilites/system_enhancements/Extra-Extras1.2/'
  };

  function unnaPath(path) {
    for (var k in MOVED) if (path.indexOf(k) === 0) { path = MOVED[k] + path.slice(k.length); break; }
    return path.replace(/\/$/, '').split('/').map(encodeURIComponent).join('/');
  }

  // a file at UNNA: the file itself, or the archive it came out of (one of
  // FILES, the entry's files). view.php shows folders only
  function unnaLink(e, f, files) {
    if (e.origin === 'added' || f.added) {
      if (!e.atUnna) return 'not in UNNA\'s archive';
      return '<a href="' + esc(UNNA + 'view.php?/' + unnaPath(e.path + '/')) + '">at unna.org</a>';
    }
    var stored = /^unna\//, at = stored.test(f.download || '') ? f : files.filter(function (x) {
      return x.role === 'archive' && stored.test(x.download || '') && f.file.indexOf(x.file + '/') === 0;
    })[0];
    var path = at ? at.download.slice(5) : e.path + '/' + f.file;   // else unwrapped from MacBinary: it lies there itself
    return '<a href="' + esc(UNNA + 'unna/' + unnaPath(path)) + '">' + esc((at || f).file) + '</a>';
  }

  function fileURL(path) {
    // packages and PDFs are served from the package host (Azure) when there is one
    if (!config.packageHost) return 'data/' + path;
    // packageHost is plain HTTP, for Newtons; a page loaded over HTTPS takes
    // the same files over HTTPS, as browsers block plain downloads from it
    var host = config.packageHost.replace(/\/$/, '');
    if (location.protocol === 'https:') host = host.replace(/^http:/, 'https:');
    return host + '/' + path;
  }

  function size(n) {
    return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' bytes';
  }

  var DOC_KINDS = { text: 'Text', word: 'Word document', rtf: 'RTF document', html: 'Web page', pdf: 'PDF', source: 'Source code' };

  function docHTML(e, d, open) {
    var head = esc(d.file) + ' <span class="sub">' + esc(DOC_KINDS[d.kind] || d.kind) +
      (d.download ? ' · <a href="' + esc(fileURL(d.download)) + '">' + (d.kind === 'pdf' ? 'open PDF' : 'download') + '</a>' : '') + '</span>';
    var body;
    if (d.text) body = '<div class="desc">' + esc(d.text) + '</div>';
    else if (d.preview != null) {
      // a long document: a file to open, with its first lines here
      var links = [];
      if (d.textDownload) links.push('<a href="' + esc(fileURL(d.textDownload)) + '">Read the full text</a> (' + size(d.textSize) + ')');
      if (d.download) links.push('<a href="' + esc(fileURL(d.download)) + '">' + (d.kind === 'pdf' ? 'Open the PDF' : 'Download the original') + '</a>');
      body = (d.preview ? '<div class="desc preview">' + esc(d.preview) + '…</div>' : '') +
        '<p class="doclinks">' + links.join(' · ') + '</p>';
    } else body = '<p class="sub">No text could be read from this file.</p>';
    return '<details class="doc"' + (open ? ' open' : '') + '><summary>' + head + '</summary>' + body + '</details>';
  }

  function partHTML(x) {
    var bits = [x.type];
    if (x.app) bits.push('app ' + x.app);
    if (x.isbn) bits.push('ISBN ' + x.isbn);
    if (x.title) bits.push('“' + x.title + '”');
    if (x.viewSize) bits.push(x.viewSize[0] + ' × ' + x.viewSize[1]);
    if (x.info) bits.push(x.info);
    return esc(bits.join(' · '));
  }

  function renderDetail(id) {
    var e = byId[id];
    if (!e) { location.hash = '#/browse'; return; }
    if (e.id !== id) { location.replace('#/app/' + encodeURIComponent(e.id)); return; }   // an entry since merged into this one
    var c = e.compat;
    var h = '<a class="back" href="#/browse">&larr; All software</a>';
    h += '<div class="head">' + iconHTML(e) + '<div><h1>' + esc(e.title) + '</h1>' +
      '<div class="sub">' + esc(KINDS[e.kind] || e.kind) + ' · ' + esc(categoryName(e)) +
      (e.alsoIn ? ' · also in ' + esc(e.alsoIn.join(', ')) : '') +
      (e.signatures && e.signatures.length ? ' · by ' + e.signatures.map(developerLink).join(', ') : '') + '</div></div></div>';
    if (e.requires && e.requires.length) {
      h += '<p class="needs">Needs ' + e.requires.map(function (id) { return byId[id] ? entryLink(byId[id]) : esc(id); }).join(', ') + ' installed.</p>';
    }
    if (e.requiredBy && e.requiredBy.length) {
      h += '<p class="needs">Needed by ' + linkList(e.requiredBy.map(function (id) { return byId[id]; }).filter(Boolean)) + '.</p>';
    }
    if (e.note) h += '<p class="note">' + noteHTML(e.note) + '</p>';
    if (e.origin === 'added' || e.updatedOn) {
      h += '<p class="provenance">' + (e.origin === 'added' ? 'Added to this catalog' : 'Files added to this entry') +
        (e.addedOn || e.updatedOn ? ' on ' + esc(e.addedOn || e.updatedOn) : '') + '.' +
        (e.provenance ? ' ' + esc(e.provenance) : '') + '</p>';
    }
    if (c) {
      h += '<div class="badges">' + (c.minOS ? badge(true, 'Newton ' + c.minOS + ' or later') : '');
      for (var k in DEVICES) h += badge(c[k], DEVICES[k], c.tested && c.tested[k]);
      h += '</div>';
    }
    // the screenshot, with the short description beside it
    var shots = e.screenshots && e.screenshots.length ? '<div class="shots">' + e.screenshots.map(function (s) {
      // curated.json's contentNote, such as "Contains nudity": shown only when asked for
      if (e.contentNote) return '<button type="button" class="reveal" data-src="data/' + esc(s) + '"><strong>' +
        esc(e.contentNote) + '</strong><span>Show the screenshot</span></button>';
      return '<img src="data/' + esc(s) + '"' + (/\.jpg$/.test(s) ? ' class="photo" alt="photo"' : ' alt="screenshot"') + '>';   // a .jpg is a photo, of hardware
    }).join('') + '</div>' : '';
    var blurb = e.description ? '<div class="blurb"><p>' + esc(e.description) + '</p>' +
      (e.descriptionSource && e.descriptionSource !== 'about' && e.descriptionSource !== 'hand' ?
        '<p class="sub">' + (e.descriptionSource === 'title' ? 'Description inferred from file name.' :
          'Description inferred from files.') + '</p>' : '') + '</div>' : '';
    if (shots || blurb) h += '<div class="lead">' + shots + blurb + '</div>';
    if (e.real) {
      h += '<h2>Tested on a real Newton</h2><p class="sub">' + (e.real.opened ? 'Opened' : 'Did not work') + ' on a ' +
        esc(e.real.device) + ' (' + esc(e.real.os) + ')' + (e.real.result ? ': ' + esc(e.real.result) : '') + '.' +
        (e.real.screenshot ? ' The screenshot was taken on it.' : '') + '</p>';
    }
    if (e.run && e.run.installs) {
      // extensions, drivers, fonts: installed, not opened
      h += '<h2>Emulator Compatibility</h2><p class="sub">Installed in Einstein (MessagePad 2000, Newton 2.1):</p><ul class="installs">' +
        e.run.installs.map(function (i) {
          return '<li>' + esc(i.package) + ': ' + (i.installed ? 'installed' : '<strong>not installed</strong>') +
            (i.messages ? '<blockquote class="said">' + i.messages.map(esc).join('<br>') + '</blockquote>' : '') + '</li>';
        }).join('') + '</ul>';
    } else if (e.run && e.run.messages && e.run.messages.length) {
      h += '<h2>The Newton said</h2>' + e.run.messages.map(function (m) {
        return '<blockquote class="said">' + esc(m) + '</blockquote>';
      }).join('') + '<p class="sub">When installed and opened in Einstein (MessagePad 2000, Newton 2.1).</p>';
    }
    if (e.run && !e.run.installs && !e.run.opened) {
      var why = e.run.error || (e.run.installErrors ? 'did not install' : e.run.open && e.run.open !== 'true' ? e.run.open : 'did not open');
      h += '<h2>Emulator Compatibility</h2><p class="sub">Did not open in Einstein (MessagePad 2000, Newton 2.1)' +
        (why === 'did not open' ? '.' : ': ' + esc(why) + '.') +
        (e.run.screenshot && !e.run.unchangedScreen ? ' This is what the screen showed:' : '') + '</p>';
      // an untouched NotePad says nothing: leave it out
      if (e.run.screenshot && !e.run.unchangedScreen) h += '<div class="shots"><img src="data/' + esc(e.run.screenshot) + '" alt="emulator screen"></div>';
    }
    var damaged = (e.packages || []).filter(function (p) { return p.damaged; });
    if (damaged.length) {
      h += '<p class="warning">' + (damaged.length === e.packages.length ? 'This copy is damaged' : damaged.length + ' of its packages are damaged') +
        ' in the archive (part of the file is missing or garbled), so it may not install. A good copy is wanted.</p>';
    }
    h += '<div id="about"></div>';
    if (e.packages && e.packages.length) {
      h += '<h2>Packages</h2><table class="files"><tr><th>Package</th><th>Name</th><th>Version</th><th>Date</th><th>Size</th></tr>';
      e.packages.forEach(function (p) {
        var flags = [p.signature === 'package1' ? 'Newton 2.x format' : 'Newton 1.x format'];
        if (p.autoRemove) flags.push('removes itself after installing');
        if (p.copyProtected) flags.push('copy-protected');
        if (p.wrapper) flags.push('was ' + p.wrapper + '-wrapped');
        if (p.damaged) flags.unshift('⚠ damaged in the archive: ' + p.damaged);
        var role = p.role && p.role !== 'main' ? ' <span class="role">' + esc(ROLES[p.role] || p.role) + '</span>' : '';
        var others = (bySha[p.sha1] || []).filter(function (x) { return x !== e; });
        if (others.length) flags.push('also included with ' + others.length + ' other ' + (others.length === 1 ? 'entry' : 'entries'));
        h += '<tr><td>' + downloadLink(e, p) + '</td><td>' + esc(p.name) + role + '</td><td>' + esc(version(p)) + '</td><td>' +
          esc(p.created || '') + '</td><td>' + size(p.size) + '</td></tr>';
        h += '<tr><td></td><td colspan="4" class="mono">' +
          (p.copyright ? esc(p.copyright) + '<br>' : '') + esc(flags.join(' · ')) + '<br>' +
          p.parts.map(partHTML).join('<br>') + '<br>SHA-1 ' + esc(p.sha1) +
          (others.length ? '<div class="also">Also included with ' + linkList(others, 8, '#/pkg/' + p.sha1) + '</div>' : '') + '</td></tr>';
      });
      h += '</table>';
    }
    h += '<div id="more"></div>';
    $('detail').innerHTML = h;
    window.scrollTo(0, 0);
    getJSON('data/entries/' + encodeURIComponent(e.id) + '.json', function (d) {
      if (!d || location.hash.indexOf(e.id) < 0) return;
      var about = '', more = '';
      var docs = d.docs || [];
      var primary = docs.filter(function (x) { return x.text && x.kind !== 'source'; })[0];
      if (e.curatedDescription) about += '<h2>About</h2><div class="desc">' + esc(e.curatedDescription) + '</div>';
      if (primary) about += (e.curatedDescription ? '' : '<h2>About</h2>') + docHTML(e, primary, true);
      var rest = docs.filter(function (x) { return x !== primary; });
      if (d.images && d.images.length) {
        more += '<h2>Images</h2><div class="gallery">' + d.images.map(function (i) {
          return '<a href="data/' + esc(i.src) + '"><img src="data/' + esc(i.src) + '" alt="" title="' + esc(i.file) + '"></a>';
        }).join('') + '</div>';
      }
      if (rest.length) {
        more += '<h2>Documents</h2>' + rest.map(function (x) { return docHTML(e, x, false); }).join('');
      }
      var files = d.files || [];
      if (files.length) {
        more += '<h2>All files</h2><table class="files"><tr><th>File</th><th>What</th><th>Size</th><th>Original at UNNA</th></tr>';
        files.forEach(function (f) {
          var what = f.role === 'document' ? DOC_KINDS[f.kind] || 'document' : f.role;
          var link = f.download ? '<a href="' + esc(fileURL(f.download)) + '">' + esc(f.file) + '</a>' :
            f.src ? '<a href="data/' + esc(f.src) + '">' + esc(f.file) + '</a>' : esc(f.file);
          more += '<tr><td>' + link + '</td><td>' + esc(what) + '</td><td>' + size(f.size) + '</td><td>' + unnaLink(e, f, files) + '</td></tr>';
        });
        more += '</table>';
      }
      $('about').innerHTML = about;
      $('more').innerHTML = more;
      if (settle) settle();
    });
  }

  // Packages damaged in the archive: a good copy is wanted.
  function damagedPackages(e) {
    return (e.packages || []).filter(function (p) { return p.damaged; });
  }

  function renderWanted() {
    var want = entries.filter(function (e) { return damagedPackages(e).length; });
    var h = '<a class="back" href="#/browse">&larr; All software</a><h1>Wanted</h1>' +
      '<p>UNNA\'s copies of these packages are damaged: part of the file is missing or garbled, so they will not install, ' +
      'or will not work once installed. If you have a good copy (from an old disk, a backup or another archive), please send it in.</p>' +
      '<table class="files"><tr><th></th><th>Software</th><th>Package</th><th>What is wrong</th></tr>';
    want.forEach(function (e) {
      damagedPackages(e).forEach(function (p, i) {
        h += '<tr><td>' + (i ? '' : iconHTML(e)) + '</td><td>' + (i ? '' : '<a href="#/app/' + encodeURIComponent(e.id) + '">' + esc(e.title) + '</a><div class="sub">' +
          esc(KINDS[e.kind] || e.kind) + ' · ' + esc(categoryName(e)) + '</div>') + '</td><td>' + esc(p.file) +
          (p.name ? '<div class="sub">' + esc(p.name) + '</div>' : '') + '</td><td>' + esc(p.damaged) + '</td></tr>';
      });
    });
    $('detail').innerHTML = h + '</table>';
  }

  function renderDeveloper(sig) {
    var list = bySig[sig] || [];
    var name = developers[sig] || sig;
    var h = '<a class="back" href="#/browse">&larr; All software</a><h1>' + esc(name) + '</h1>' +
      '<p class="sub">' + list.length + ' ' + (list.length === 1 ? 'entry' : 'entries') + ' with the signature <code>:' + esc(sig) + '</code>' +
      (name !== sig ? ', named from the copyright notices in its packages' : '') + '.</p>' +
      '<div class="grid">' + list.map(tileHTML).join('') + '</div>';
    $('detail').innerHTML = h;
    window.scrollTo(0, 0);
  }

  // One package file and every entry that ships it.
  function renderPackage(sha) {
    var list = bySha[sha] || [];
    var p = null;
    list.forEach(function (e) { (e.packages || []).forEach(function (x) { if (x.sha1 === sha) p = p || x; }); });
    var h = '<a class="back" href="#/browse">&larr; All software</a>';
    if (!p) { $('detail').innerHTML = h + '<p>No such package.</p>'; return; }
    h += '<h1>' + esc(p.name) + '</h1><p class="sub">' + (p.role && p.role !== 'main' && p.role !== 'part' ? esc(ROLES[p.role]) + ' · ' : '') +
      'version ' + esc(version(p)) + ' · ' + esc(p.created || '') + ' · ' + size(p.size) + (p.copyright ? ' · ' + esc(p.copyright) : '') +
      '<br>SHA-1 ' + esc(sha) + '</p><h2>Included with ' + list.length + ' ' + (list.length === 1 ? 'entry' : 'entries') + '</h2>' +
      '<div class="grid">' + list.map(tileHTML).join('') + '</div>';
    $('detail').innerHTML = h;
    window.scrollTo(0, 0);
  }

  // ------------------------------------------------- keeping one's place
  // Every history entry gets a key; views[key] is where the reader was on that
  // page, for Back, Forward and reload. For the list that is the filters and
  // the tile at the top of the window: tiles off screen have estimated heights
  // (content-visibility), so a scroll offset alone would miss.
  var FILTERS = ['q', 'device', 'kind', 'category', 'includes', 'curation', 'origin'];
  var views = {}, current = null, lastList = null, resume = false, settle = null;
  try { views = JSON.parse(sessionStorage.getItem('views')) || {}; } catch (err) { /* no storage */ }

  function saveView() {
    if (!current) return;
    var v = { y: window.pageYOffset };
    if (!$('list').hidden) {
      v.filters = FILTERS.map(function (k) { return $(k).value; });
      v.shown = shown;
      var tiles = $('list').children;
      for (var i = 0; v.y > 0 && i < tiles.length; i++) {
        var r = tiles[i].getBoundingClientRect();
        if (r.bottom > 0) { v.tile = i; v.top = r.top; break; }
      }
      lastList = v;
    }
    views[current] = v;
  }

  // The saved view to go back to, if this page is one the reader was on.
  function enterView(browse) {
    var key = history.state && history.state.key, v = key && views[key];
    if (!v && browse && resume) v = lastList;   // the "All software" link
    resume = false;
    if (!key) {
      key = String(Date.now()) + Math.random();
      try { history.replaceState({ key: key }, ''); } catch (err) { key = null; }
    }
    current = key;
    return v || null;
  }

  function restorePlace(v) {
    var tile = v.tile == null ? null : $('list').children[v.tile], tries = 4;
    if (!tile) {
      // a page still loading documents and pictures is too short: again as
      // they arrive, until the reader does something (see init)
      settle = function () { window.scrollTo(0, v.y); };
      settle();
      return;
    }
    // again as the tiles around it get their real heights
    (function step() {
      if ($('list').hidden || !tile.parentNode) return;
      window.scrollBy(0, tile.getBoundingClientRect().top - v.top);
      if (--tries && window.requestAnimationFrame) requestAnimationFrame(step);
    })();
  }

  function route() {
    saveView();
    var m = location.hash.match(/^#\/app\/(.+)$/), dev = location.hash.match(/^#\/dev\/(.+)$/),
      pkg = location.hash.match(/^#\/pkg\/([0-9a-f]+)$/),
      browse = location.hash.match(/^#\/browse(?:\?(.*))?$/),
      wanted = location.hash === '#/wanted', page = !!(m || dev || pkg || wanted),
      home = !page && !browse;
    var view = enterView(browse);
    settle = null;
    $('home').hidden = !home;
    $('list').hidden = page || home;
    $('filters').hidden = page || home;
    $('detail').hidden = !page;
    window.scrollTo(0, 0);
    if (home) renderHome();
    else if (browse && view && view.filters) {
      FILTERS.forEach(function (k, i) { $(k).value = view.filters[i]; });
      shown = view.shown || PAGE;   // Infinity is stored as null
      renderList();
    }
    else if (browse && browse[1]) {
      // #/browse?q=...&category=...: from the home page's search and links
      var params = {};
      browse[1].split('&').forEach(function (kv) {
        var i = kv.indexOf('=');
        if (i > 0) params[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1).replace(/\+/g, ' '));
      });
      FILTERS.forEach(function (k) {
        $(k).value = params[k] || '';
      });
      shown = PAGE;
      renderList();
    }
    else if (m) renderDetail(decodeURIComponent(m[1]));
    else if (dev) renderDeveloper(decodeURIComponent(dev[1]));
    else if (pkg) renderPackage(pkg[1]);
    else if (wanted) renderWanted();
    else renderList();
    if (view) restorePlace(view);
  }

  // ---------------------------------------------------------------- home

  function homeItems(list) {
    return (list || []).map(function (x) {
      var id = typeof x === 'string' ? x : x.id, e = byId[id];
      if (!e) { if (window.console) console.warn('home.json: no entry ' + id); return null; }
      return { e: e, blurb: typeof x === 'string' ? null : x.blurb };
    }).filter(Boolean);
  }

  function cardHTML(it) {
    var e = it.e, shot = !e.contentNote && e.screenshots && e.screenshots[0];
    var art = shot ? '<img class="shot' + (/\.jpg$/.test(shot) ? ' photo' : '') + '" src="data/' + esc(shot) + '" alt="" loading="lazy">'
      : '<div class="noshot">' + iconHTML(e) + '</div>';
    var text = it.blurb || e.description || e.summary || '';
    return '<a class="card" href="#/app/' + encodeURIComponent(e.id) + '">' + art +
      '<div class="card-body"><div class="card-title">' + iconHTML(e, 'small') + '<span>' + esc(e.title) + '</span></div>' +
      '<div class="card-sub">' + esc(KINDS[e.kind] || e.kind) + ' · ' + esc(e.category[0]) + '</div>' +
      (text ? '<p>' + esc(text) + '</p>' : '') + '</div></a>';
  }

  function rowHTML(id, title, items, more) {
    if (!items.length) return '';
    return '<section class="row" id="' + id + '"><div class="row-head"><h2>' + esc(title) + '</h2>' +
      (more ? '<a href="' + more + '">See all</a>' : '') +
      '<span class="row-nav"><button type="button" data-dir="-1" aria-label="Scroll left">&#8249;</button>' +
      '<button type="button" data-dir="1" aria-label="Scroll right">&#8250;</button></span></div>' +
      '<div class="strip">' + items.map(cardHTML).join('') + '</div></section>';
  }

  function renderHome() {
    var featured = homeItems(home.featured);
    var fresh = homeItems(home['new']);
    if (!fresh.length) {   // the latest additions
      fresh = entries.filter(function (e) { return e.origin === 'added'; })
        .sort(function (a, b) { return (b.addedOn || '') < (a.addedOn || '') ? -1 : 1; })
        .slice(0, 12).map(function (e) { return { e: e }; });
    }
    var opened = entries.filter(function (e) { return e.run && e.run.opened; }).length;
    var counts = {};
    entries.forEach(function (e) { counts[e.category[0]] = (counts[e.category[0]] || 0) + 1; });
    var cats = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; }).slice(0, 8);
    var collage = (home.hero ? homeItems(home.hero) : featured)
      .filter(function (it) { return it.e.screenshots && !it.e.contentNote; }).slice(0, 3);
    var h = '<div class="hero"><div class="hero-text">' +
      '<img src="logo.svg" alt="" class="hero-logo"><h1>Newton App Catalog</h1>' +
      '<p class="intro">' + esc(home.intro || '') + '</p>' +
      '<form id="homeSearch" role="search"><input id="hq" type="search" placeholder="Search ' + entries.length.toLocaleString() +
      ' titles, descriptions and authors" autocomplete="off"><button type="submit">Search</button></form>' +
      '<div class="chips">' + cats.map(function (c) {
        return '<a href="#/browse?category=' + encodeURIComponent(c) + '">' + esc(c) + ' <span>' + counts[c] + '</span></a>';
      }).join('') + '</div>' +
      '<p class="stats">' + entries.length.toLocaleString() + ' titles · ' + opened.toLocaleString() +
      ' opened in the emulator · <a href="#/browse">browse them all</a></p></div>' +
      '<div class="collage">' + collage.map(function (it, i) {
        return '<a href="#/app/' + encodeURIComponent(it.e.id) + '" class="c' + i + '" title="' + esc(it.e.title) + '">' +
          '<img src="data/' + esc(it.e.screenshots[0]) + '" alt="' + esc(it.e.title) + '"></a>';
      }).join('') + '</div></div>';
    h += rowHTML('rowNew', 'New in the catalog', fresh, fresh.length && !home['new'].length ? '#/browse?origin=added' : null);
    h += rowHTML('rowFeatured', 'Featured', featured);
    $('home').innerHTML = h;
    $('homeSearch').onsubmit = function (ev) {
      ev.preventDefault();
      location.hash = '#/browse?q=' + encodeURIComponent($('hq').value.trim());
    };
    Array.prototype.forEach.call($('home').querySelectorAll('.row'), function (row) {
      var strip = row.querySelector('.strip'), nav = row.querySelector('.row-nav');
      var buttons = row.querySelectorAll('.row-nav button');
      Array.prototype.forEach.call(buttons, function (b) {
        b.onclick = function () { strip.scrollBy({ left: +b.getAttribute('data-dir') * strip.clientWidth * 0.9, behavior: 'smooth' }); };
      });
      // the buttons only when the row is wider than the screen, each off at its end
      function update() {
        var max = strip.scrollWidth - strip.clientWidth;
        nav.hidden = max <= 1;
        buttons[0].disabled = strip.scrollLeft <= 1;
        buttons[1].disabled = strip.scrollLeft >= max - 1;
      }
      strip.addEventListener('scroll', update, { passive: true });
      window.addEventListener('resize', update);
      update();
    });
  }

  function fillSelect(sel, values, labels) {
    values.forEach(function (v) {
      var o = document.createElement('option');
      o.value = v; o.textContent = labels ? labels[v] || v : v;
      sel.appendChild(o);
    });
  }

  function init(data) {
    var key = function (e) { return e.title.toLowerCase().replace(/^[^a-z0-9]+/, ''); };
    entries = data.entries.slice().sort(function (a, b) { return key(a) < key(b) ? -1 : 1; });
    developers = data.developers || {};
    entries.forEach(function (e) {
      byId[e.id] = e;
      (e.formerIds || []).forEach(function (id) { byId[id] = e; });
      (e.packages || []).forEach(function (p) { (bySha[p.sha1] = bySha[p.sha1] || []).push(e); });
      (e.signatures || []).forEach(function (s) { if (developers[s]) (bySig[s] = bySig[s] || []).push(e); });
    });
    Object.keys(bySha).forEach(function (k) {   // one entry once, even with two copies of the file
      bySha[k] = bySha[k].filter(function (x, i, a) { return a.indexOf(x) === i; });
    });
    var nWanted = entries.filter(function (e) { return damagedPackages(e).length; }).length;
    $('wantedLink').textContent = 'Wanted (' + nWanted + ')';
    var kinds = {}, cats = {};
    entries.forEach(function (e) { kinds[e.kind] = 1; cats[e.category[0]] = 1; });
    fillSelect($('kind'), Object.keys(kinds).sort(), KINDS);
    fillSelect($('category'), Object.keys(cats).sort());
    var curLabels = {};
    CURATION_LIST.forEach(function (c) {
      curLabels[c[0]] = c[1] + ' (' + entries.filter(function (e) { return c[2](e); }).length + ')';
    });
    fillSelect($('curation'), CURATION_LIST.map(function (c) { return c[0]; }), curLabels);
    var roleCount = {};
    entries.forEach(function (e) {
      var seen = {};
      (e.packages || []).forEach(function (p) { if (p.role && p.role !== 'main' && p.role !== 'part' && p.role !== 'alt' && !seen[p.role]) { seen[p.role] = 1; roleCount[p.role] = (roleCount[p.role] || 0) + 1; } });
    });
    var roleKeys = Object.keys(roleCount).sort(function (a, b) { return roleCount[b] - roleCount[a]; });
    var roleLabels = {};
    roleKeys.forEach(function (r) {
      var label = ROLES[r] || r;
      roleLabels[r] = 'Includes ' + (/^[aeiou]/.test(label) ? 'an ' : 'a ') + label + ' (' + roleCount[r] + ')';
    });
    fillSelect($('includes'), roleKeys, roleLabels);
    var nAdded = entries.filter(function (e) { return e.origin === 'added'; }).length;
    fillSelect($('origin'), ['unna', 'added'], {
      unna: 'From UNNA in 2006 (' + (entries.length - nAdded) + ')', added: 'Added since (' + nAdded + ')' });
    FILTERS.forEach(function (id) {
      var timer = null;
      $(id).addEventListener(id === 'q' ? 'input' : 'change', function () {
        shown = PAGE;
        // typing: wait for a pause before listing everything again
        clearTimeout(timer);
        if (id === 'q') timer = setTimeout(renderList, 120); else renderList();
      });
    });
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual';   // restorePlace does it
    $('detail').addEventListener('click', function (ev) {
      if (ev.target.className === 'back' && !(ev.metaKey || ev.ctrlKey || ev.shiftKey)) resume = true;
    });
    $('detail').addEventListener('load', function () { if (settle) settle(); }, true);   // pictures
    ['wheel', 'touchstart', 'mousedown', 'keydown'].forEach(function (t) {
      window.addEventListener(t, function () { settle = null; }, { passive: true });
    });
    window.addEventListener('hashchange', route);
    window.addEventListener('pagehide', function () {
      saveView();
      try { sessionStorage.setItem('views', JSON.stringify(views)); } catch (err) { /* no storage */ }
    });
    route();
  }

  function getJSON(url, cb) {
    var x = new XMLHttpRequest();
    x.open('GET', url);
    x.setRequestHeader('Cache-Control', 'no-cache');   // always the latest data
    x.onload = function () { cb(x.status === 200 ? JSON.parse(x.responseText) : null); };
    x.onerror = function () { cb(null); };
    x.send();
  }

  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('.reveal');
    if (!b) return;
    var img = document.createElement('img');
    img.src = b.getAttribute('data-src');
    img.alt = 'screenshot';
    b.parentNode.replaceChild(img, b);
  });

  // emulator.json: what happened when each app ran in Einstein
  function merge(data, runs) {
    if (!runs) return;
    data.entries.forEach(function (e) {
      var r = runs[e.id];
      if (!r) return;
      e.run = r;
      if (r.screenshot && r.opened && !e.screenshots) e.screenshots = [r.screenshot];   // curated.json's own come first
      if (e.compat && r.opened) {
        e.compat.tested = { mp2000: true };
      }
    });
  }

  // real-newton.json: what happened on a real Newton, for apps the emulator could not open
  function mergeReal(data, tests) {
    if (!tests) return;
    data.entries.forEach(function (e) {
      var r = tests[e.id];
      if (!r) return;
      e.real = r;
      if (!r.opened) return;
      if (r.screenshot && !(e.screenshots && e.screenshots.length)) e.screenshots = [r.screenshot];
      if (e.compat) {
        e.compat.tested = e.compat.tested || {};
        e.compat.tested[r.badge] = true;
      }
    });
  }

  getJSON('config.json', function (cfg) {
    config = cfg || {};
  getJSON('home.json', function (h) {
    home = h || {};
  getJSON('data/catalog.json', function (data) {
    getJSON('data/emulator.json', function (runs) {
    getJSON('data/real-newton.json', function (tests) {
      merge(data, runs);
      mergeReal(data, tests);
      init(data);
    });
    });
  });
  });
  });
})();
