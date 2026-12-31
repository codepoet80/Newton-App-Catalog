# Newton-App-Catalog

A catalog of Apple Newton software, in the spirit of the webOS App Museum: every title from the United Network of Newton Archives (UNNA), with metadata read from the packages themselves, Extras icons, screenshots taken in the Einstein emulator, and device compatibility.

The site (`site/`) is a few plain PHP pages that read `site/data/catalog.json` (and `emulator.json`): no database, no framework, no build step. The pages work without JavaScript, so old machines can use them, and each entry has its own address and link preview. An on-device browser for the Newton is planned.

## Building the data

1. Mirror UNNA (`../unna-mirror/fetch.py`): the 2006 torrent snapshot of unna.org.
2. Extract:
   ```sh
   tools/extract.py
   ```
   Only folders whose files changed since the last run are read again (what the others held is kept in `.work/scan.pickle`), so after an edit to a readme, `curated.json` or `descriptions.json` just run it again. `--fresh` reads everything; so does the first run after a change to the code that reads files.
   With no arguments it reads the trees named in `sources.json`: the UNNA mirror, and the software this catalog adds (see "Adding software"). `tools/extract.py MIRROR OUT [WORK] [--also DIR]` still names them by hand.
   Every leaf folder of UNNA becomes an entry. Packages are found by their contents, also inside `.hqx`/`.sit`/`.sea`/`.zip` archives (unpacked with `unar`, `brew install unar`), and a package that came out of an archive (or a MacBinary wrapper) is copied, unpacked, to `site/data/unpacked/`. Everything else is downloaded from where it lies in the mirror. From each package: name, app symbols, title, version, dates, copyright, part types, the toolkit and platform file it was built with, the view size, and the icon (as PNG). Descriptions come from the readmes.
3. Screenshots:
   ```sh
   tools/screenshots.py site/data --workers 4
   ```
   Runs every application in headless Einstein emulators (MessagePad 2000 ROM, `Newton-Toolkit/Tools/emu.py`), starting each from a clean Newton: install, open, screenshot. Results go to `site/data/emulator.json`.

4. Publish to Azure Blob Storage: copy `example-config.json` to `config.json` (gitignored), fill in the container's URL, a SAS token for it (Read, Add, Create, Write, List; no Delete) and the plain-HTTP host it is served at, then:
   ```sh
   tools/upload.py --dry-run    # what would be sent
   tools/upload.py
   ```
   The container is laid out as the mirror is: `unna/...` (the UNNA mirror, exactly as fetched), `added/...` (the catalog's additions, as they came) and `unpacked/<sha1>/<name>` (only what came out of archives, content-addressed). A file that lies loose in the mirror is linked at its own path, so nothing is stored twice. It sends only what the container lacks, and never deletes. Then it sets `site/config.json`'s `packageHost`, so the site's downloads come from the container; with no `packageHost`, the site links to `site/data/`. A Newton can't speak modern TLS, so serve the container under a host that also answers plain HTTP (a custom domain with "secure transfer required" off), as `appstorage.webosarchive.org` does for the App Museum.

## Where things live

- **In the repo:** all metadata. `site/data/catalog.json` (generated from the packages), `site/data/icons/`, `site/data/screenshots/`, `site/data/emulator.json`, and `curated.json`, the hand corrections (titles, descriptions, compat) that `extract.py` lays over the generated data, so they survive every regeneration. Edit `curated.json`, never `catalog.json`.
- **In Azure:** the files themselves: the UNNA mirror, the additions and what was unpacked from archives (`site/data/unpacked/`, gitignored). Locally, `site/data/unna` and `site/data/added` are links to the two trees (made by `extract.py`, gitignored), so the site serves files from the same paths as the container.

## Compatibility

Inferred per entry (`compat` in `catalog.json`), marked `basis: inferred`:

- **minOS**: 2.1 if built with the Newton 2.1 platform file; 2.0 if it is a `package1` or built for 2.0; otherwise 1.x.
- **mp100** (MessagePad, 100–130 on Newton 1.x), **mp120_20** (120/130 on Newton 2.0): the OS fits and the main view fits a 240 x 336 screen.
- **mp2000** (2000/2100, Newton 2.1): always.
- **emate** (eMate 300, 480 x 320): the main view is at most about 320 high.

An app that opened in the emulator is marked as tested on the MessagePad 2000.
Results from a real Newton, for apps the emulator could not open, are kept by hand in
`site/data/real-newton.json`; those that opened are marked as tested on that model.

## Layout

- `tools/newtonpkg.py`: reads packages and decodes NewtonScript objects.
- `tools/extract.py`: builds `catalog.json`, icons and the unpacked packages.
- `tools/screenshots.py`: runs the apps in Einstein (screenshots repacked as 4-bit PNGs by `tools/pngpack.py`). Apps that did not open keep what the screen showed (often an error or a registration dialog), shown separately on the site. It uses its own Einstein, built by `tools/build_einstein.sh`: the one in `../Einstein` plus `tools/einstein-owner-name.patch`, so the screens show "Newton User" and never your name. Without it, the tool stops.
- `tools/upload.py`: sends the packages to Azure (standard library only, SharedKey auth).
- `site/`: the web catalog.
  - `index.php` (home), `browse.php` (search and filters), `app.php?id=` (an entry), `dev.php?sig=` (a developer), `pkg.php?sha1=` (a package file), `wanted.php`, `install.php` (installing on the Newton itself, linked from its slim pages).
  - `preview.php?id=`: draws an entry's picture for link previews, the screenshot with the icon as a badge. It needs PHP's GD extension; without it, previews show the plain screenshot.
  - `inc/data.php`: prepares the data. The first page asked for after a data file changes reads the whole catalog once and keeps a compact copy in the server's temporary folder; there is nothing to build or clear.
  - `inc/page.php`: the frame around every page, tiles, icons, link preview tags.
  - `inc/newton.php`, `gif.php`: for the Newton's own browsers (Courier, Oboe, NetHopper, Newt's Cape), which get the same pages made to fit: shorter lists, documents read in parts, and screenshots as small gray GIFs. `finish()` in `inc/page.php` does the rest, and sends each page's length.
  - `site.js`: conveniences only (results as you type, arrows on the home page's rows). `old-links.js` sends on the addresses the site used to have (`/#/app/<id>`).
  - `style.css`: the plain rule first, the modern one after it, so that old browsers get a simple page.

## curated.json

Hand corrections by entry id, laid over the generated catalog on every run of
`extract.py`. Any field may be set (`title`, `kind`, `compat`...); besides:

- `kind`: worked out from the Newton packages (`application`, `book`, `driver`...).
  An entry without any is `desktop` (software for a Mac, PC or Unix) under
  `macos`, `windows` and `unix`, `source` under `development/source`, and
  `document` elsewhere; set `kind` where that is wrong, and `disc` for an image
  or copy of a disk or CD.
- `description`: shown above the readme as the entry's About text.
- `alsoIn`: more categories the entry shows under (`["games"]`).
- `note`: one line shown on the entry page. `[words](http://...)` makes a link.
- `roles`: the role of single packages, by file, where the guess is wrong:
  `{"Game2000.pkg": "alt"}` (`alt`: another complete version of the software).
- `firstPublished`: the year new software first came out (`2026`). From 2026 on
  it gets the "New" badge; a new version of older software does not.
- `screenshots`: pictures to show instead of the emulator's, such as the
  author's own: paths under `site/data` (`["screenshots/x.png"]`).
- `requires`: what the software needs installed: entry ids, or the name of
  software that is not in the archive (any text with a space). The entries
  named get a "Needed by" link back.

And settings, whose keys start with `_`:

- `_together`: book folders that are one work in several parts, kept as one
  entry instead of one per title.
- `_versions`: folders that are versions of one software, newest first, shown as
  one entry: `{"drivers/ata/ATASupport": ["ATASupport1.0RC6.1", ...]}`. The
  newest gives the title, compatibility and icon; the packages of the others
  get the role `alt`. An archive lying loose in a category folder is named with
  its extension (`"unix/unixnpi": ["unixnpi-1.1.3.tar.gz", ...]`). Links to the entries they used to be still work.
- `_collections`: folders of unrelated software side by side (Apple's sample
  code): each item in them becomes an entry of its own.
- `_developers`: names for package signatures, where the copyright notices do
  not settle it (`"VtHick": "Catamount Software"`).

## How some things are worked out

- **Package roles.** Each package is the entry's `main` software, or a
  `registration` helper, `remover`, `unlocker`, `runtime`, `installer`,
  `manual`, `font` or other `part`, from its name and part titles. Helpers
  never give an entry its title, kind or icon.
- **Developers.** A signature (`:SAS`) is named by the copyright holder most of
  its packages give. NTK's Apple notice and Paperback's David Fedor notice are
  tool defaults and count only for Apple's and Paperback's own signatures;
  `:SIG`, NTK's default signature, names no one. A name seen on under half a
  signature's packages is a guess, so the signature itself is shown.
- **Lost line breaks.** Some plain-text readmes reached UNNA with their Mac line
  endings stripped. `documents.py` puts them back where the text shows a seam:
  a heading number, a sentence running into the next, a word joined to a
  capitalized one, and words a wrap ran together (checked against macOS's
  spelling checker, built from `tools/spell/known.swift`).
- **Emulator tries.** An app is tried alone; if it does not open, or says
  something is missing, again with its runtime, part and font packages; then
  with the clock set to its own time (demos that expired). What alerts say is
  kept as the entry's compatibility notes.

## descriptions.json

A one- or two-sentence description of every entry, shown beside its
screenshot. `tools/describe.py batches` writes what is known about each entry
(its About or readme, packages, files, what its screen showed in the
emulator) into batches for a reader to describe; `describe.py merge` reads the
results back. Each description says where it came from: `about` (the
software's own documentation), `files` (its packages, screen and other files)
or `title` (little more than its name); the page marks the last two. Fix one
by hand by editing its text and setting `"source": "hand"`, which a later merge
keeps.

## Adding software

UNNA's snapshot is from 2006 and rarely changes; this catalog keeps adding to
it. Added software lives in its own tree (`added` in `sources.json`, now
`../unna-mirror/catalog-additions/files`), laid out the way UNNA is
(`games/ColumbosMysteryCapers/...`), and goes to the same storage as the rest.
Each addition is recorded in `additions.json`, in this repo: when it was
added and where the copy came from, which the entry page shows in place of
UNNA's links. The site's Source filter and a "new" mark on the tile set them
apart.

A record in `additions.json` can also cover files added to a folder the 2006
snapshot has: the entry then says when files were added to it. `"unna": true`
marks what UNNA itself filed after 2006, so the page links to it there.

```sh
tools/add.py ~/Downloads/SomeApp games --source "Read from the author's original disk, 1996"
```

`add.py` copies a folder (the package with its readme and anything else) or a
single file into the tree as CATEGORY/NAME, leaving out Finder's dot files.
It stops if a package is already in the catalog (`--force` to add anyway),
records the addition, runs `extract.py`, points out other entries with the
same app (another version?), and runs the emulator for the new entry. Then:

- a description in `descriptions.json`, `"source": "hand"` (or a describe
  batch: `describe.py batches site/data OUT --only-missing`)
- curated fields as for any entry: `title`, `kind`, `note`, `requires` in
  `curated.json`
- a readme next to the package says what it is and where this copy came
  from, for anyone who downloads it

## The home page

`site/home.json`, edited by hand and read by the site as it is (no rebuild):
`intro` (the paragraph under the title), `hero` (the three screenshots in the
collage), `featured` and `new` (entry ids in the order shown; an entry's id is
in its address, `app.php?id=<id>`). An item can be `{"id": ..., "blurb": "..."}`
to say something other than the entry's description. An empty `new` shows the
latest additions from `additions.json`. The full list with filters is at
`browse.php`; the home page's search and category links open it filtered
(`browse.php?q=chess`, `browse.php?category=games`).

## Deploying

The site is `site/`: PHP 7.4 or later with its standard extensions (128 MB
`memory_limit` is enough), no build step. On the web server:

```sh
git clone https://github.com/codepoet80/Newton-App-Catalog.git
# serve Newton-App-Catalog/site/ as the web root (or any path under it)
git -C Newton-App-Catalog pull   # to update
```

Downloads come from the storage container in `site/config.json`, so the
server needs nothing else. For nginx, the site's `server` block needs PHP and
`index.php` as an index page (the socket's name depends on the PHP version):

```nginx
index index.php index.html;
location ~ \.php$ {
    try_files $uri =404;
    include fastcgi_params;
    fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
    fastcgi_pass unix:/run/php/php-fpm.sock;
}
```

To try it locally: `php -S localhost:8000 -t site`. Rebuilding the data (`extract.py`, `screenshots.py`)
needs the UNNA mirror, the additions and the tools in `Newton-Toolkit`; the
server doesn't.
