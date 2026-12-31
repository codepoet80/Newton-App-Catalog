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
<p>A package you download with Oboe goes to the In Box. To install it from there you need Newton OS 2.1 and these, installed from a computer the first time:</p>
<p><a href="<?= entry_url('internet-nhttplib3-5') ?>">NHttpLib 3.5</a> (Oboe needs it too)<br>
<a href="<?= entry_url('internet-ntox1-9') ?>">NTox 1.9</a><br>
<a href="<?= entry_url('drivers-irda-icvc2-6') ?>">IC/VC 2.6</a></p>
<p>Then, for each package:</p>
<p>1. Tap its name on the entry's page, and wait for "Package saved to your In Box".<br>
2. Open InOut and tap the package. It says that stationery is not installed: that is normal.<br>
3. Tap the tag button (the first of the four at the bottom) and pick Put Away.<br>
4. Tap Put Away again. The package is installed, and leaves the In Box.</p>
<p>Oboe takes packages up to 512 KB. Install larger ones from a computer.</p>
</div></main>
<?php page_bottom();
