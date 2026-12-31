<?php
/* A screenshot or icon as a small GIF in 16 grays, for the Newton's own browsers:
   gif.php?f=screenshots/games-windfall.png */
require __DIR__ . '/inc/page.php';

const MAX_BYTES = 16000;   // Oboe takes 16 KB

$file = param('f');
if (!preg_match('/^(?:screenshots|icons)\/[A-Za-z0-9._-]+\.(png|jpg)$/', $file) || !is_file(site_file('data/' . $file))) {
    http_response_code(404);
    exit;
}
$im = function_exists('imagegif') ? @imagecreatefromstring((string)file_get_contents(site_file('data/' . $file))) : false;
if (!$im) {
    header('Location: data/' . $file);
    exit;
}
imagepalettetotruecolor($im);

/* $width pixels wide, each to the nearest of so many grays */
function gif($im, int $width, int $grays): string {
    $w = min($width, imagesx($im));
    $h = (int)round(imagesy($im) * $w / imagesx($im));
    $small = imagecreatetruecolor($w, $h);
    imagefill($small, 0, 0, 0xFFFFFF);   // an icon's background is clear
    imagecopyresampled($small, $im, 0, 0, 0, 0, $w, $h, imagesx($im), imagesy($im));
    $gif = imagecreate($w, $h);
    $step = 255 / ($grays - 1);
    for ($i = 0; $i < $grays; $i++) {
        $c = (int)round($step * $i);
        imagecolorallocate($gif, $c, $c, $c);
    }
    for ($y = 0; $y < $h; $y++) {
        for ($x = 0; $x < $w; $x++) {
            $c = imagecolorat($small, $x, $y);
            $gray = (($c >> 16 & 255) * 299 + ($c >> 8 & 255) * 587 + ($c & 255) * 114) / 1000;
            imagesetpixel($gif, $x, $y, (int)round($gray / $step));
        }
    }
    ob_start();
    imagegif($gif);
    return ob_get_clean();
}

// the best that fits
foreach ([[240, 16], [240, 8], [240, 4], [200, 4], [160, 4], [120, 4], [80, 4]] as [$width, $grays]) {
    $data = gif($im, $width, $grays);
    if (strlen($data) <= MAX_BYTES) break;
}
header('Content-Type: image/gif');
send_length(strlen($data));
header('Cache-Control: public, max-age=604800, no-transform');
echo $data;
