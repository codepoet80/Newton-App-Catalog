<?php
/* Packages damaged in the archive: a good copy is wanted. */
require __DIR__ . '/inc/page.php';

page_top(['title' => 'Wanted', 'path' => 'wanted.php',
    'description' => 'Newton packages whose only archived copy is damaged. If you have a good one, from an old disk or a backup, please send it in.']);
?>
<main><div id="detail">
<?= back_link() ?>

<h1>Wanted</h1>
<p>UNNA's copies of these packages are damaged: part of the file is missing or garbled, so they will not install,
or will not work once installed. If you have a good copy (from an old disk, a backup or another archive), please send it in.</p>
<?php
if (newton()) {
    foreach (catalog('list') as $row) {
        if (in_array('damaged', $row['curation'] ?? [], true)) echo '<p><a href="', entry_url($row['id']), '">', esc($row['title']), '</a><br>', esc($row['category']), "</p>\n";
    }
    echo "</div></main>\n";
    page_bottom();
    exit;
}
?>
<table class="files"><tr><th></th><th>Software</th><th>Package</th><th>What is wrong</th></tr>
<?php
foreach (catalog('list') as $row) {
    if (!in_array('damaged', $row['curation'] ?? [], true)) continue;
    $e = entry($row['id']);
    $first = true;
    foreach ($e['packages'] as $p) {
        if (empty($p['damaged'])) continue;
        echo '<tr><td>', $first ? icon($e) : '', '</td><td>', $first ? '<a href="' . entry_url($e['id']) . '">' . esc($e['title']) . '</a><div class="sub">' .
            esc(KINDS[$e['kind']] ?? $e['kind']) . ' · ' . esc(implode(' / ', $e['category'])) . '</div>' : '', '</td><td class="long">', esc($p['file']),
            !empty($p['name']) ? '<div class="sub">' . esc($p['name']) . '</div>' : '', '</td><td>', esc($p['damaged']), "</td></tr>\n";
        $first = false;
    }
}
?>
</table>
</div></main>
<?php page_bottom();
