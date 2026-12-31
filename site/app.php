<?php
/* One entry: app.php?id=games-windfall */
require __DIR__ . '/inc/page.php';

const UNNA = 'http://www.unna.org/';
const DOC_KINDS = ['text' => 'Text', 'word' => 'Word document', 'rtf' => 'RTF document', 'html' => 'Web page', 'pdf' => 'PDF', 'source' => 'Source code'];
// what UNNA has filed elsewhere than the 2006 copy, or this catalog, has it
const MOVED = [
    'books/Entertainment/AltTvMst3kEpisodeGuide/' => 'books/Entertainment/MST3kEpisodes/',
    'games/Puzzle/Puzzle.pkg' => 'games/Puzzle/Puzzle/Puzzle.pkg',
    'games/Puzzle/readme.txt' => 'games/Puzzle/Puzzle/readme.txt',
    'graphics/NewtonRoger/' => 'graphics/',
    'macos/Packager/' => 'macos/',
    'unix/Get4KDEAddressbook/' => 'unix/',
    'utilites/names_enhancements/AffiliatePlus/' => 'utilites/names_enhancements/AffiliatePlus1.1/',
    'utilites/names_enhancements/URLHelper/' => 'utilites/names_enhancements/URLHelper1.0/',
    'utilites/patches/nobday.pkg' => 'utilites/patches/NoBdayPartyUtility/nobday.pkg',
    'utilites/system_enhancements/Extra-Extras/' => 'utilites/system_enhancements/Extra-Extras1.2/',
];

function unna_path(string $path): string {
    foreach (MOVED as $from => $to) {
        if (strpos($path, $from) === 0) { $path = $to . substr($path, strlen($from)); break; }
    }
    return implode('/', array_map('rawurlencode', explode('/', rtrim($path, '/'))));
}

/* A file at UNNA: the file itself, or the archive it came out of (one of
   $files, the entry's files). view.php shows folders only. */
function unna_link(array $e, array $f, array $files): string {
    if (($e['origin'] ?? '') === 'added' || !empty($f['added'])) {
        if (empty($e['atUnna'])) return "not in UNNA's archive";
        return '<a href="' . esc(UNNA . 'view.php?/' . unna_path($e['path'] . '/')) . '">at unna.org</a>';
    }
    $stored = function ($x) { return strpos($x['download'] ?? '', 'unna/') === 0; };
    $at = $stored($f) ? $f : null;
    foreach ($at ? [] : $files as $x) {
        if ($x['role'] === 'archive' && $stored($x) && strpos($f['file'], $x['file'] . '/') === 0) { $at = $x; break; }
    }
    $path = $at ? substr($at['download'], 5) : $e['path'] . '/' . $f['file'];   // else unwrapped from MacBinary: it lies there itself
    return '<a href="' . esc(UNNA . 'unna/' . unna_path($path)) . '">' . esc(($at ?? $f)['file']) . '</a>';
}

// a note is plain text, except that [words](http://...) is a link
function note(string $s): string {
    return preg_replace('/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/', '<a href="$2">$1</a>', esc($s));
}

/* Links to other entries, from [id, title] pairs; no id: just the title. */
function links(array $pairs): string {
    return implode(', ', array_map(function ($x) {
        return $x[0] === null ? esc($x[1]) : '<a href="' . entry_url($x[0]) . '">' . esc($x[1]) . '</a>';
    }, $pairs));
}

/* A document's text, its lines ended with <br> for browsers that don't get
   "white-space: pre-wrap" from the style sheet. */
function lines(string $s): string { return str_replace(["\r\n", "\r", "\n"], '<br>', esc($s)); }

function badge(bool $on, string $label, bool $tested = false): string {
    // the words in "plain" are for browsers without the style sheet, which crosses out what is not
    return '<span class="badge ' . ($tested ? 'tested' : ($on ? 'yes' : 'no')) . '">' . ($on ? '' : '<span class="plain">not </span>') . esc($label) .
        '<span class="plain">' . ($tested ? ' (tested)' : '') . "<br></span></span>\n";
}

function document(array $d, bool $open): string {
    $download = !empty($d['download']) ? esc(file_url($d['download'])) : '';
    $pdf = $d['kind'] === 'pdf';
    $h = '<details class="doc"' . ($open ? ' open' : '') . '><summary>' . esc($d['file']) . ' <span class="sub">' . esc(DOC_KINDS[$d['kind']] ?? $d['kind']) .
        ($download ? ' · <a href="' . $download . '">' . ($pdf ? 'open PDF' : 'download') . '</a>' : '') . '</span></summary>';
    if (($d['text'] ?? '') !== '') {
        $h .= '<div class="desc">' . lines($d['text']) . '<br></div>';
    } elseif (isset($d['preview'])) {
        // a long document: a file to open, with its first lines here
        $links = [];
        if (!empty($d['textDownload'])) $links[] = '<a href="' . esc(file_url($d['textDownload'])) . '">Read the full text</a> (' . size_text($d['textSize']) . ')';
        if ($download) $links[] = '<a href="' . $download . '">' . ($pdf ? 'Open the PDF' : 'Download the original') . '</a>';
        $h .= ($d['preview'] !== '' ? '<div class="desc preview">' . lines($d['preview']) . '…<br></div>' : '') . '<p class="doclinks">' . implode(' · ', $links) . '</p>';
    } else {
        $h .= '<p class="sub">No text could be read from this file.</p>';
    }
    return $h . "</details>\n";
}

/* Each package once: an archive often holds the same file several times, loose
   and in an archive within. "copies" are the other places it was found. */
function unique_packages(array $packages): array {
    $out = [];
    foreach ($packages as $p) {
        $k = $p['sha1'] . ' ' . ($p['release'] ?? '');
        if (!isset($out[$k])) {
            $out[$k] = $p + ['copies' => []];
            continue;
        }
        // the one with a role of its own stands for them all
        $rank = function ($p) { return ['main' => 0, 'part' => 2][$p['role'] ?? 'main'] ?? 1; };
        $old = $out[$k];
        [$keep, $other] = $rank($p) < $rank($old) ? [$p, $old] : [$old, $p];
        $keep['copies'] = array_merge($old['copies'], [$other['file']]);
        $out[$k] = $keep;
    }
    return array_values($out);
}

function part(array $x): string {
    $bits = [$x['type']];
    if (!empty($x['app'])) $bits[] = 'app ' . $x['app'];
    if (!empty($x['isbn'])) $bits[] = 'ISBN ' . $x['isbn'];
    if (!empty($x['title'])) $bits[] = '“' . $x['title'] . '”';
    if (!empty($x['viewSize'])) $bits[] = $x['viewSize'][0] . ' × ' . $x['viewSize'][1];
    if (!empty($x['info'])) $bits[] = $x['info'];
    return esc(implode(' · ', $bits));
}

/* The start of a text, cut between words. */
function excerpt(string $s, int $max): string {
    $s = trim(preg_replace('/\s+/u', ' ', $s) ?? $s);
    if (!preg_match('/^.{' . $max . '}./us', $s)) return $s;
    preg_match('/^.{1,' . $max . '}(?=\s)/us', $s, $m);
    return ($m[0] ?? substr($s, 0, $max)) . '…';
}

$id = param('id');
$e = entry($id);
if (!$e) not_found('There is no such entry in the catalog.');
if ($e['id'] !== $id) {   // an entry since merged into this one
    header('Location: ' . entry_url($e['id']), true, 301);
    exit;
}
// the documents, pictures and files; the id is one the catalog has, so it is safe in a path
$more = read_json(site_file('data/entries/' . $e['id'] . '.json')) ?? [];
$e['packages'] = unique_packages($e['packages'] ?? []);
if (newton()) {
    require __DIR__ . '/inc/newton.php';
    if (param('part') !== '') {
        newton_part($e, $more, param('part'), (int)param('page'));
        exit;
    }
}
$compat = $e['compat'] ?? null;
$run = $e['run'] ?? [];
$real = $e['real'] ?? null;
$packages = $e['packages'] ?? [];
$shots = $e['screenshots'] ?? [];
$kind = KINDS[$e['kind']] ?? $e['kind'];
$about = $e['description'] ?? '';

// the picture for link previews: drawn by preview.php where PHP has GD, else the screenshot itself
$shot = $shots && empty($e['contentNote']) ? 'data/' . $shots[0] : null;
$preview = $shot;
if (function_exists('imagecreatetruecolor') && ($shot || !empty($e['icon']))) {
    $made = array_map(function ($f) { return (int)@filemtime(site_file($f)); },
        array_filter(['preview.php', $shot, !empty($e['icon']) ? 'data/' . $e['icon'] : null]));
    $preview = 'preview.php?id=' . rawurlencode($e['id']) . '&v=' . max($made);   // v: sites keep a picture until its address changes
}
page_top([
    'title' => $e['title'],
    'description' => $about !== '' ? excerpt($about, 280) : $e['title'] . ': ' . lower($kind) . ' for the Apple Newton, in the Newton App Catalog.',
    'path' => entry_url($e['id']),
    'image' => $preview,
    'size' => $preview !== $shot ? [1200, 630] : null,
    'alt' => ($shot ? (substr($shot, -4) === '.jpg' ? 'Photo of ' : 'Screenshot of ') : 'Icon of ') . $e['title'],
]);
?>
<main>
<div id="detail">
<?= back_link() ?>

<div class="head"><?= icon($e) ?><div><h1><?= esc($e['title']) ?></h1>
<div class="sub"><?= esc($kind) ?> · <?= esc(implode(' / ', $e['category'])) ?><?php
if (!empty($e['alsoIn'])) echo ' · also in ', esc(implode(', ', $e['alsoIn']));
if (!empty($e['signatures'])) {
    echo ' · by ', implode(', ', array_map(function ($s) {
        return $s[1] === null ? esc($s[0]) : '<a href="dev.php?sig=' . rawurlencode($s[0]) . '">' . esc($s[1]) . '</a>';
    }, $e['signatures']));
}
?></div></div></div>
<?php
if (!empty($e['requires'])) echo '<p class="needs">Needs ', links($e['requires']), " installed.</p>\n";
if (!empty($e['requiredBy'])) {
    $n = count($e['requiredBy']) - 8;
    echo '<p class="needs">Needed by ', links(array_slice($e['requiredBy'], 0, 8)), $n > 0 ? " and $n more" : '', ".</p>\n";
}
if (!empty($e['note'])) echo '<p class="note">', note($e['note']), "</p>\n";
$added = ($e['origin'] ?? '') === 'added';
if ($added || !empty($e['updatedOn'])) {
    $on = ($e['addedOn'] ?? '') ?: ($e['updatedOn'] ?? '');
    echo '<p class="provenance">', $added ? 'Added to this catalog' : 'Files added to this entry', $on ? ' on ' . esc($on) : '', '.',
        !empty($e['provenance']) ? ' ' . esc($e['provenance']) : '', "</p>\n";
}
if ($compat) {
    echo '<div class="badges">', !empty($compat['minOS']) ? badge(true, 'Newton ' . $compat['minOS'] . ' or later') : '';
    foreach (DEVICES as $k => $label) echo badge(!empty($compat[$k]), $label, !empty($compat['tested'][$k]));
    echo "</div>\n";
}

// the screenshot, with the short description beside it
if ($shots || $about !== '') {
    echo '<div class="lead', count($shots) === 1 ? ' one' : '', '">';
    if ($shots && newton()) {
        echo '<p><a href="', part_url($e, 'screens'), '">', count($shots) > 1 ? count($shots) . ' screenshots' : 'Screenshot', '</a>',
            !empty($e['contentNote']) ? ' (' . esc($e['contentNote']) . ')' : '', "</p>\n";
    } elseif ($shots) {
        echo '<div class="shots">';
        foreach ($shots as $s) {
            // curated.json's contentNote, such as "Contains nudity": shown only when asked for
            if (!empty($e['contentNote'])) {
                echo '<a class="reveal" href="data/', esc($s), '"><strong>', esc($e['contentNote']), '</strong> <span>Show the screenshot</span></a>';
            } else {   // a .jpg is a photo, of hardware
                echo '<img src="data/', esc($s), '"', dims('data/' . $s, substr($s, -4) === '.jpg' ? 480 : 240, 720), substr($s, -4) === '.jpg' ? ' class="photo" alt="photo"' : ' alt="screenshot"', '>';
            }
        }
        echo '</div>';
    }
    if ($about !== '') {
        $source = $e['descriptionSource'] ?? '';
        echo '<div class="blurb"><p>', esc($about), '</p>', in_array($source, ['', 'about', 'hand'], true) ? '' :
            '<p class="sub">Description inferred from ' . ($source === 'title' ? 'file name' : 'files') . '.</p>', '</div>';
    }
    echo "</div>\n";
}

if ($real) {
    echo '<h2>Tested on a real Newton</h2><p class="sub">', !empty($real['opened']) ? 'Opened' : 'Did not work', ' on a ', esc($real['device']),
        ' (', esc($real['os']), ')', !empty($real['result']) ? ': ' . esc($real['result']) : '', '.',
        !empty($real['screenshot']) ? ' The screenshot was taken on it.' : '', "</p>\n";
}
if (isset($run['installs'])) {
    // extensions, drivers, fonts: installed, not opened
    echo '<h2>Emulator Compatibility</h2><p class="sub">Installed in Einstein (MessagePad 2000, Newton 2.1):</p><ul class="installs">';
    $said = [];
    foreach ($run['installs'] as $i) {
        $said[] = '<li>' . esc($i['package']) . ': ' . (!empty($i['installed']) ? 'installed' : '<strong>not installed</strong>') .
            (!empty($i['messages']) ? '<blockquote class="said">' . implode('<br>', array_map('esc', $i['messages'])) . '</blockquote>' : '') . '</li>';
    }
    echo implode('', array_unique($said)), "</ul>\n";
} else {
    if (!empty($run['messages'])) {
        echo '<h2>The Newton said</h2>';
        foreach ($run['messages'] as $m) echo '<blockquote class="said">', esc($m), '</blockquote>';
        echo "<p class=\"sub\">When installed and opened in Einstein (MessagePad 2000, Newton 2.1).</p>\n";
    }
    if ($run && empty($run['opened'])) {
        $open = $run['open'] ?? '';
        $why = !empty($run['error']) ? $run['error'] : (!empty($run['installErrors']) ? 'did not install' : ($open !== '' && $open !== 'true' ? $open : ''));
        // an untouched NotePad says nothing: leave it out
        $screen = !newton() && !empty($run['screenshot']) && empty($run['unchangedScreen']) ? $run['screenshot'] : null;
        echo '<h2>Emulator Compatibility</h2><p class="sub">Did not open in Einstein (MessagePad 2000, Newton 2.1)', $why !== '' ? ': ' . esc($why) : '', '.',
            $screen ? ' This is what the screen showed:' : '', '</p>', $screen ? '<div class="shots"><img src="data/' . esc($screen) . '"' . dims('data/' . $screen, 240, 720) . ' alt="emulator screen"></div>' : '', "\n";
    }
}
$damaged = count(array_filter($packages, function ($p) { return !empty($p['damaged']); }));
if ($damaged) {
    echo '<p class="warning">', $damaged === count($packages) ? 'This copy is damaged' : $damaged . ' of its packages are damaged',
        " in the archive (part of the file is missing or garbled), so it may not install. A good copy is wanted.</p>\n";
}

if (newton()) {
    newton_sections($e, $more);
    $packages = $more = [];
}

$docs = $more['docs'] ?? [];
foreach ($docs as $i => $d) {
    if (($d['text'] ?? '') !== '' && $d['kind'] !== 'source') {
        echo '<h2>About</h2>', document($d, true);
        unset($docs[$i]);
        break;
    }
}

if ($packages) {
    echo '<h2>Packages</h2><table class="files"><tr><th>Package</th><th>Name</th><th>Version</th><th>Date</th><th>Size</th></tr>', "\n";
    foreach ($packages as $p) {
        $flags = [];
        if (!empty($p['damaged'])) $flags[] = 'damaged in the archive: ' . $p['damaged'];
        $flags[] = $p['signature'] === 'package1' ? 'Newton 2.x format' : 'Newton 1.x format';
        if (!empty($p['autoRemove'])) $flags[] = 'removes itself after installing';
        if (!empty($p['copyProtected'])) $flags[] = 'copy-protected';
        if (!empty($p['wrapper'])) $flags[] = 'was ' . $p['wrapper'] . '-wrapped';
        [$n, $also] = $p['also'] ?? [0, []];
        if ($n) $flags[] = 'also included with ' . plural($n, 'other entry', 'other entries');
        $role = $p['role'] ?? 'main';
        $parts = explode('/', $p['file']);
        echo '<tr><td class="long">', !empty($p['download']) ? '<a href="' . esc(file_url($p['download'])) . '" download>' . esc(end($parts)) . '</a>' : esc($p['file']),
            '</td><td class="long">', esc($p['name']), $role !== 'main' ? ' <span class="role">' . esc(ROLES[$role] ?? $role) . '</span>' : '',
            '</td><td>', esc(version($p)), '</td><td>', esc($p['created'] ?? ''), '</td><td>', size_text($p['size']), "</td></tr>\n",
            '<tr><td class="blank"></td><td colspan="4" class="mono long">', !empty($p['copyright']) ? esc($p['copyright']) . '<br>' : '', esc(implode(' · ', $flags)), '<br>',
            implode('<br>', array_map('part', $p['parts'])), '<br>SHA-1 ', esc($p['sha1']);
        if ($p['copies']) {
            $others = count($p['copies']) - 3;
            echo '<div class="also">The same file is also here as ', esc(implode(', ', array_slice($p['copies'], 0, 3))), $others > 0 ? " and $others more" : '', '</div>';
        }
        if ($n) {
            echo '<div class="also">Also included with ', links($also),
                $n > count($also) ? ' and <a href="pkg.php?sha1=' . esc($p['sha1']) . '">' . ($n - count($also)) . ' more</a>' : '', '</div>';
        }
        echo "</td></tr>\n";
    }
    echo "</table>\n";
}

if (!empty($more['images'])) {
    echo '<h2>Images</h2><div class="gallery">';
    foreach ($more['images'] as $i) {
        echo '<a href="data/', esc($i['src']), '"><img src="data/', esc($i['src']), '"', dims('data/' . $i['src'], 300, 200), ' alt="" title="', esc($i['file']), '" loading="lazy"></a>';
    }
    echo "</div>\n";
}
if ($docs) {
    echo '<h2>Documents</h2>';
    foreach ($docs as $d) echo document($d, false);
}
if (!empty($more['files'])) {
    echo '<h2>All files</h2><table class="files"><tr><th>File</th><th>What</th><th>Size</th><th>Original at UNNA</th></tr>', "\n";
    foreach ($more['files'] as $f) {
        $url = !empty($f['download']) ? file_url($f['download']) : (!empty($f['src']) ? 'data/' . $f['src'] : null);
        echo '<tr><td class="long">', $url ? '<a href="' . esc($url) . '">' . esc($f['file']) . '</a>' : esc($f['file']), '</td><td>',
            esc($f['role'] === 'document' ? DOC_KINDS[$f['kind'] ?? ''] ?? 'document' : $f['role']), '</td><td>', size_text($f['size']), '</td><td class="long">',
            unna_link($e, $f, $more['files']), "</td></tr>\n";
    }
    echo "</table>\n";
}
?>
</div>
</main>
<?php page_bottom();
