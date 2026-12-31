<?php
/* How to install a package downloaded on the Newton itself. Linked from the
   entries' pages for the Newton's own browsers. */
require __DIR__ . '/inc/page.php';

page_top(['title' => 'Installing on your Newton', 'path' => 'install.php',
    'description' => 'How to install a package that a Newton has downloaded itself, from its In Box.']);
?>
<main><div id="detail">
<?= back_link() ?>

<h1>Installing on your Newton</h1>
<p>With <a href="<?= entry_url('drivers-irda-icvc0-5-2') ?>">IC/VC 0.5.2</a>, a package you download with Oboe installs itself. Install IC/VC from a computer first.</p>
<p>Then tap a package's name on its entry's page, and wait: "Package saved to your In Box" comes first, then "Installing".</p>
<p>For a package that was in the In Box before IC/VC:</p>
<p>1. Open InOut and tap the package. It says that stationery is not installed: that is normal.<br>
2. Tap the tag button (the first of the four at the bottom) and pick Put Away.<br>
3. Tap Put Away again.</p>
<p>IC/VC 2.6 does the same, but takes about 85 KB of working memory and may not start on a Newton with little to spare.</p>
<p>Oboe takes packages up to 512 KB. Install larger ones from a computer.</p>
</div></main>
<?php page_bottom();
