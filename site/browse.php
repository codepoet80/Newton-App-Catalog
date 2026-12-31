<?php
/* The list of everything, with search and filters, in pages. */
require __DIR__ . '/inc/page.php';

define('PER_PAGE', newton() ? 40 : 120);
$meta = catalog('meta');

$f = [];
foreach (['q', 'device', 'kind', 'category', 'includes', 'curation', 'origin'] as $k) $f[$k] = param($k);
$words = preg_split('/\s+/u', lower($f['q']), -1, PREG_SPLIT_NO_EMPTY) ?: [];
$text = $words ? catalog('search') : [];

$found = [];
foreach (catalog('list') as $i => $e) {
    if ($f['origin'] !== '' && ($e['origin'] ?? 'unna') !== $f['origin']) continue;
    if ($f['kind'] !== '' && $e['kind'] !== $f['kind']) continue;
    if ($f['category'] !== '' && $e['category'] !== $f['category'] && !in_array($f['category'], $e['alsoIn'] ?? [], true)) continue;
    if ($f['device'] !== '' && !in_array($f['device'], $e['runs'], true)) continue;
    if ($f['curation'] !== '' && !in_array($f['curation'], $e['curation'] ?? [], true)) continue;
    if ($f['includes'] !== '' && !in_array($f['includes'], array_column($e['others'] ?? [], 1), true)) continue;
    foreach ($words as $w) if (strpos($text[$i], $w) === false) continue 2;
    $found[] = $e;
}
$pages = max(1, (int)ceil(count($found) / PER_PAGE));
$page = min($pages, max(1, (int)param('page')));

function list_url(array $f, int $page): string {
    $query = array_filter($f, 'strlen') + ($page > 1 ? ['page' => $page] : []);
    return 'browse.php' . ($query ? '?' . http_build_query($query) : '');
}

function select(string $name, string $title, string $any, array $options, string $now): string {
    $h = '<select name="' . $name . '" title="' . esc($title) . '"><option value="">' . esc($any) . '</option>';
    foreach ($options as $v => $label) {
        $h .= '<option value="' . esc($v) . '"' . ((string)$v === $now ? ' selected' : '') . '>' . esc($label) . '</option>';
    }
    return $h . "</select>\n";
}

$categories = array_keys($meta['categories']);
sort($categories, SORT_STRING);
$includes = $curation = [];
foreach ($meta['roles'] as $r => $n) {
    $label = ROLES[$r] ?? $r;
    $includes[$r] = 'Includes ' . (preg_match('/^[aeiou]/', $label) ? 'an ' : 'a ') . $label . ' (' . $n . ')';
}
foreach (CURATION as $k => $label) $curation[$k] = $label . ' (' . $meta['curation'][$k] . ')';

$title = $f['q'] !== '' ? 'Search: ' . $f['q'] : ($f['category'] !== '' ? 'Browse ' . $f['category'] : 'Browse');
page_top(['title' => $title, 'path' => list_url($f, $page), 'noindex' => $f['q'] !== '' || $f['curation'] !== '']);
?>
<?php if (newton()): ?>
<?php if (!no_forms()): ?>
<form action="browse.php" method="get"><input name="q" type="text" value="<?= esc($f['q']) ?>"> <button type="submit">Search</button></form>
<?php endif ?>
<p><?php foreach ($categories as $c) echo '<a href="browse.php?category=', rawurlencode($c), '">', esc($c), "</a>\n"; ?></p>
<?php else: ?>
<form id="filters" action="browse.php" method="get">
  <input name="q" type="search" value="<?= esc($f['q']) ?>" placeholder="Search titles, descriptions, authors" autocomplete="off">
  <?= select('device', 'Runs on', 'Any Newton', ['mp100' => 'MessagePad 100–130 (Newton 1.x)', 'mp120_20' => 'MessagePad 120/130 (Newton 2.0)',
      'mp2000' => 'MessagePad 2000/2100', 'emate' => 'eMate 300'], $f['device']) ?>
  <?= select('kind', 'Kind', 'All kinds', array_intersect_key(KINDS, $meta['kinds']), $f['kind']) ?>
  <?= select('category', 'Category', 'All categories', array_combine($categories, $categories), $f['category']) ?>
  <?= select('includes', 'Includes a package that is', 'Includes: anything', $includes, $f['includes']) ?>
  <?= select('curation', 'Needs curation', 'Curation: all', $curation, $f['curation']) ?>
  <?= select('origin', 'Where it comes from', 'Source: all', ['unna' => 'From UNNA in 2006 (' . ($meta['total'] - $meta['added']) . ')',
      'added' => 'Added since (' . $meta['added'] . ')'], $f['origin']) ?>
  <button type="submit">Search</button>
</form>
<?php endif ?>
<main id="results">
<p id="count"><?= count($found) ?> of <?= $meta['total'] ?><?= $pages > 1 ? ', page ' . $page . ' of ' . $pages : '' ?></p>
<div class="grid">
<?php foreach (array_slice($found, ($page - 1) * PER_PAGE, PER_PAGE) as $e) echo tile($e, $f['q'], $f['includes']); ?>
</div>
<?php if ($pages > 1): ?>
<p class="pages">
<?php if ($page > 1): ?><a href="<?= esc(list_url($f, $page - 1)) ?>" rel="prev">&larr; Previous</a>
<?php endif;
for ($i = 1; $i <= $pages; $i++) echo $i === $page ? "<strong>$i</strong>\n" : '<a href="' . esc(list_url($f, $i)) . "\">$i</a>\n";
if ($page < $pages): ?><a href="<?= esc(list_url($f, $page + 1)) ?>" rel="next">Next &rarr;</a>
<?php endif ?>
</p>
<?php endif ?>
</main>
<?php page_bottom();
