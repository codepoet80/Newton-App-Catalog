<?php
/* The lower half of an entry's page for the Newton's own browsers, which run
   out of memory on long ones: documents are read in parts, and packages,
   documents and files are listed some at a time.
     app.php?id=...&part=doc3&page=2     the document's second page
     app.php?id=...&part=packages&page=2
     app.php?id=...&part=screens         its screenshots, one to a page */

const DOC_PAGE = 2500;    // characters
const DOC_START = 500;   // as much of the first document as the entry's own page shows
const LIST_PAGE = 12;
const LIST_START = 4;
const HOME_NEW = 8;
const HOME_FEATURED = 6;

/* A text cut between words. */
function pages(string $s, int $max): array {
    $s = trim(str_replace(["\r\n", "\r"], "\n", $s));
    return preg_match_all('/\S.{0,' . ($max - 1) . '}(?=\s|$)|\S.{0,' . ($max - 1) . '}/us', $s, $m) ? $m[0] : [];
}

function part_url(array $e, string $part, int $page = 1): string {
    return entry_url($e['id']) . '&amp;part=' . $part . ($page > 1 ? '&amp;page=' . $page : '');
}

function pager(array $e, string $part, int $page, int $of): string {
    if ($of < 2) return '';
    return '<p>Page ' . $page . ' of ' . $of . ($page > 1 ? ' <a href="' . part_url($e, $part, $page - 1) . '">Previous</a>' : '') .
        ($page < $of ? ' <a href="' . part_url($e, $part, $page + 1) . '">Next</a>' : '') . "</p>\n";
}

function newton_package(array $p): string {
    $parts = explode('/', $p['file']);
    $name = esc(end($parts));
    $role = $p['role'] ?? 'main';
    $about = array_filter([$p['name'], $role !== 'main' ? ROLES[$role] ?? $role : '', version($p), size_text($p['size']),
        !empty($p['damaged']) ? 'damaged in the archive' : ''], 'strlen');
    return '<p>' . (!empty($p['download']) ? '<a href="' . esc(file_url($p['download'])) . '">' . $name . '</a>' : $name) .
        '<br>' . esc(implode(' · ', $about)) . "</p>\n";
}

function newton_document(array $e, array $d, int $i): string {
    $text = ($d['text'] ?? '') !== '' || ($d['preview'] ?? '') !== '';
    $kind = esc(DOC_KINDS[$d['kind']] ?? $d['kind']);
    if ($text) return '<p><a href="' . part_url($e, 'doc' . $i) . '">' . esc($d['file']) . '</a><br>' . $kind . "</p>\n";
    return '<p>' . (!empty($d['download']) ? '<a href="' . esc(file_url($d['download'])) . '">' . esc($d['file']) . '</a>' : esc($d['file'])) . '<br>' . $kind . "</p>\n";
}

function newton_file(array $f): string {
    $url = !empty($f['download']) ? file_url($f['download']) : (!empty($f['src']) ? 'data/' . $f['src'] : '');
    return '<p>' . ($url ? '<a href="' . esc($url) . '">' . esc($f['file']) . '</a>' : esc($f['file'])) . '<br>' . size_text($f['size']) . "</p>\n";
}

/* What there is to list: name => [heading, items, how to write one] */
function newton_lists(array $e, array $more): array {
    $write = function ($d, $i) use ($e) { return newton_document($e, $d, $i); };
    return [
        'packages' => ['Packages', $e['packages'] ?? [], 'newton_package'],
        'docs' => ['Documents', $more['docs'] ?? [], $write],
        'files' => ['All files', $more['files'] ?? [], 'newton_file'],
    ];
}

/* The home page: names only. */
function newton_home(array $meta, array $new, array $featured): void {
    $names = function (array $items) {
        return implode('<br>', array_map(function ($e) { return '<a href="' . entry_url($e['id']) . '">' . esc($e['title']) . '</a>'; }, $items));
    };
    echo "<main>\n";
    if (!no_forms()) echo '<form action="browse.php" method="get"><input name="q" type="text"> <button type="submit">Search</button></form>', "\n";
    echo '<p>', number_format($meta['total']), " titles:\n", implode("\n", array_map(function ($c) {
        return '<a href="browse.php?category=' . rawurlencode($c) . '">' . esc($c) . '</a>';
    }, array_keys($meta['categories']))), "</p>\n";
    echo '<h2>New</h2><p>', $names(array_slice($new, 0, HOME_NEW)), "</p>\n";
    echo '<h2>Featured</h2><p>', $names(array_slice($featured, 0, HOME_FEATURED)), "</p>\n</main>\n";
    page_bottom();
}

/* The entry's own page. */
function newton_sections(array $e, array $more): void {
    foreach ($more['docs'] ?? [] as $i => $d) {
        if (($d['text'] ?? '') === '' || $d['kind'] === 'source') continue;
        $start = pages($d['text'], DOC_START);
        if (!$start) continue;
        echo '<h2>About</h2><p>', esc($d['file']), '</p><p>', lines($start[0]), "</p>\n";
        if (count($start) > 1) echo '<p><a href="', part_url($e, 'doc' . $i), '">Read it all</a> (', size_text(strlen($d['text'])), ")</p>\n";
        break;
    }
    foreach (newton_lists($e, $more) as $name => [$heading, $items, $write]) {
        if (!$items) continue;
        if ($name === 'files') {
            echo '<p><a href="', part_url($e, 'files'), '">All files</a> (', count($items), ")</p>\n";
            continue;
        }
        echo '<h2>', $heading, "</h2>\n";
        foreach (array_slice($items, 0, LIST_START, true) as $i => $x) echo $write($x, $i);
        if (count($items) > LIST_START) echo '<p><a href="', part_url($e, $name), '">All ', count($items), "</a></p>\n";
        if ($name === 'packages') echo '<p><a href="install.php">How to install</a>', "</p>\n";
    }
}

/* A page of its own for one document or list. */
function newton_part(array $e, array $more, string $part, int $page): void {
    $lists = newton_lists($e, $more);
    $doc = preg_match('/^doc(\d+)$/', $part, $m) ? $more['docs'][(int)$m[1]] ?? null : null;
    if ($part === 'screens' && !empty($e['screenshots'])) $lists['screens'] = ['Screenshots', $e['screenshots'], function ($s) {
        return '<p><img src="data/' . esc($s) . '" alt="screenshot"></p>' . "\n";
    }];
    if (!$doc && !isset($lists[$part])) not_found('There is no such page in this entry.');
    if ($doc) {
        $heading = $doc['file'];
        $pages = pages(($doc['text'] ?? '') !== '' ? $doc['text'] : ($doc['preview'] ?? ''), DOC_PAGE);
    } else {
        [$heading, $items, $write] = $lists[$part];
        $pages = array_chunk($items, $part === 'screens' ? 1 : LIST_PAGE, true);
    }
    $page = max(1, min($page, count($pages)));
    page_top(['title' => $heading . ' - ' . $e['title'], 'description' => '', 'path' => entry_url($e['id']), 'noindex' => true]);
    echo '<main><p><a href="', entry_url($e['id']), '">Back to ', esc($e['title']), '</a></p><h1>', esc($heading), "</h1>\n";
    if ($doc) {
        echo '<p>', lines($pages[$page - 1] ?? ''), "</p>\n";
        if (($doc['text'] ?? '') === '' && !empty($doc['textDownload'])) {
            echo '<p>This is only the start. <a href="', esc(file_url($doc['textDownload'])), '">The full text</a> is ', size_text($doc['textSize']), ".</p>\n";
        }
    } else {
        foreach ($pages[$page - 1] ?? [] as $i => $x) echo $write($x, $i);
    }
    echo pager($e, $part, $page, count($pages)), "</main>\n";
    page_bottom();
}
