<?php
/* Everything with one developer's signature: dev.php?sig=codepoet80 */
require __DIR__ . '/inc/page.php';

$sig = param('sig');
$name = catalog('meta')['developers'][$sig] ?? null;
if ($name === null) not_found('There is no such developer in the catalog.');
$list = array_filter(catalog('list'), function ($e) use ($sig) { return in_array($sig, $e['by'] ?? [], true); });
$entries = plural(count($list), 'entry', 'entries');

page_top(['title' => $name, 'description' => 'Newton software by ' . $name . ': ' . $entries . ' in the Newton App Catalog.',
    'path' => 'dev.php?sig=' . rawurlencode($sig)]);
?>
<main><div id="detail">
<?= back_link() ?>

<h1><?= esc($name) ?></h1>
<p class="sub"><?= $entries ?> with the signature <code>:<?= esc($sig) ?></code><?= $name !== $sig ? ', named from the copyright notices in its packages' : '' ?>.</p>
<div class="grid">
<?php foreach ($list as $e) echo tile($e); ?>
</div>
</div></main>
<?php page_bottom();
