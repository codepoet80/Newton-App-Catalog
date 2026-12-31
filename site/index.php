<?php
/* The home page. Its text and lists are in home.json, edited by hand. */
// a link as finish() writes it for Courier
if (preg_match('/^[0-9a-z]{7}\/(app|browse|dev|pkg)\.php\?(.*)$/', $_SERVER['QUERY_STRING'] ?? '', $m)) {
    parse_str($m[2], $_GET);
    require __DIR__ . '/' . $m[1] . '.php';
    exit;
}
require __DIR__ . '/inc/page.php';

$home = read_json(site_file('home.json')) ?? [];
$meta = catalog('meta');
$list = catalog('list');
$rows = array_column($list, null, 'id');

function home_items(array $ids, array $rows): array {
    $items = [];
    foreach ($ids as $x) {
        $id = is_array($x) ? $x['id'] : $x;
        if (!isset($rows[$id])) { error_log('home.json: no entry ' . $id); continue; }
        $items[] = $rows[$id] + ['blurb' => is_array($x) ? $x['blurb'] ?? null : null];
    }
    return $items;
}

function card(array $e): string {
    $shot = $e['shot'] ?? null;
    $text = $e['blurb'] ?? $e['text'] ?? '';
    return '<a class="card" href="' . entry_url($e['id']) . '">' .
        ($shot ? '<div class="crop' . (substr($shot, -4) === '.jpg' ? ' whole' : '') . '"><img class="shot' .
                (substr($shot, -4) === '.jpg' ? ' photo' : '') . '" src="data/' . esc($shot) . '"' . dims('data/' . $shot, 200, 300) . ' alt=""></div>'
            : '<div class="noshot">' . icon($e) . '</div>') .
        '<div class="card-body"><div class="card-title">' . icon($e, 'small') . '<span>' . esc($e['title']) . '</span><br></div>' .
        '<div class="card-sub">' . esc(KINDS[$e['kind']] ?? $e['kind']) . ' · ' . esc($e['category']) . '</div>' .
        ($text !== '' ? '<p>' . esc($text) . '</p>' : '') . "</div></a>\n";
}

function row(string $title, array $items, string $more = ''): string {
    if (!$items) return '';
    // site.js shows the arrows where the row can scroll
    return '<section class="row"><div class="row-head"><h2>' . esc($title) . '</h2>' .
        ($more ? '<a href="' . esc($more) . '">See all</a>' : '') . '</div>' .
        '<div class="strip">' . implode('', array_map('card', $items)) . "</div></section>\n";
}

$featured = home_items($home['featured'] ?? [], $rows);
$new = home_items($home['new'] ?? [], $rows);
$automatic = !$new;
if ($automatic) {   // the latest additions
    $new = array_filter($list, function ($e) { return ($e['origin'] ?? '') === 'added'; });
    usort($new, function ($a, $b) { return strcmp($b['addedOn'] ?? '', $a['addedOn'] ?? ''); });
    $new = array_slice($new, 0, 12);
}
$collage = array_filter(!empty($home['hero']) ? home_items($home['hero'], $rows) : $featured, function ($e) { return isset($e['shot']); });
$collage = array_slice($collage, 0, 3);

page_top(['home' => true]);
if (newton()) {   // a real one runs out of memory on the whole page
    require __DIR__ . '/inc/newton.php';
    newton_home($meta, $new, $featured);
    exit;
}
?>
<main>
<div id="home">
<div class="hero"><div class="hero-text">
  <img src="logo.png" alt="" class="hero-logo" width="72" height="72"><h1>Newton App Catalog</h1>
  <p class="intro"><?= esc($home['intro'] ?? '') ?></p>
  <form id="homeSearch" action="browse.php" method="get" role="search">
    <input name="q" type="search" placeholder="Search <?= number_format($meta['total']) ?> titles, descriptions and authors" autocomplete="off">
    <button type="submit">Search</button>
  </form>
  <div class="chips">
<?php foreach (array_slice($meta['categories'], 0, 8, true) as $c => $n): ?>
    <a href="browse.php?category=<?= rawurlencode($c) ?>"><?= esc($c) ?> <span><?= $n ?></span></a>
<?php endforeach ?>
  </div>
  <p class="stats"><?= number_format($meta['total']) ?> titles · <?= number_format($meta['opened']) ?> opened in the emulator · <a href="browse.php">browse them all</a></p>
</div>
<div class="collage">
<?php foreach ($collage as $i => $e): ?>
  <a href="<?= entry_url($e['id']) ?>" class="c<?= $i ?>" title="<?= esc($e['title']) ?>"><img src="data/<?= esc($e['shot']) ?>"<?= dims('data/' . $e['shot'], 180, 270) ?> alt="<?= esc($e['title']) ?>"></a>
<?php endforeach ?>
</div></div>
<?= row('New in the catalog', $new, $automatic ? 'browse.php?origin=added' : '') ?>
<?= row('Featured', $featured) ?>
</div>
</main>
<?php page_bottom();
