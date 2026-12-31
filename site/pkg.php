<?php
/* One package file and every entry that ships it: pkg.php?sha1=... */
require __DIR__ . '/inc/page.php';

$sha = param('sha1');
$ids = catalog('packages')[$sha] ?? null;
if (!$ids) not_found('There is no such package in the catalog.');
$rows = array_column(catalog('list'), null, 'id');
$p = array_column(entry($ids[0])['packages'], null, 'sha1')[$sha];
$role = $p['role'] ?? 'main';

page_top(['title' => $p['name'], 'path' => 'pkg.php?sha1=' . $sha,
    'description' => 'A Newton package included with ' . plural(count($ids), 'entry', 'entries') . ' in the Newton App Catalog.']);
?>
<main><div id="detail">
<?= back_link() ?>

<h1><?= esc($p['name']) ?></h1>
<p class="sub"><?= $role !== 'main' && $role !== 'part' ? esc(ROLES[$role] ?? $role) . ' · ' : '' ?>version <?= esc(version($p)) ?> · <?= esc($p['created'] ?? '') ?> · <?= size_text($p['size']) ?><?= !empty($p['copyright']) ? ' · ' . esc($p['copyright']) : '' ?>

<br>SHA-1 <?= esc($sha) ?></p>
<h2>Included with <?= plural(count($ids), 'entry', 'entries') ?></h2>
<div class="grid">
<?php foreach ($ids as $id) echo tile($rows[$id]); ?>
</div>
</div></main>
<?php page_bottom();
