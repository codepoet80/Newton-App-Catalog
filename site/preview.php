<?php
/* The picture for an entry's link previews: preview.php?id=games-windfall
   The middle of the screenshot, close up, with the icon as a badge
   on it and the catalog's name. */
require __DIR__ . '/inc/page.php';

const WIDTH = 1200;
const HEIGHT = 630;

function load(string $path) {
    $im = @imagecreatefromstring((string)@file_get_contents(site_file('data/' . $path)));
    if ($im) imagepalettetotruecolor($im);
    return $im;
}

function rounded($im, int $x, int $y, int $w, int $h, int $r, int $color): void {
    imagefilledrectangle($im, $x + $r, $y, $x + $w - $r, $y + $h, $color);
    imagefilledrectangle($im, $x, $y + $r, $x + $w, $y + $h - $r, $color);
    foreach ([$x + $r, $x + $w - $r] as $cx) {
        foreach ([$y + $r, $y + $h - $r] as $cy) imagefilledellipse($im, $cx, $cy, 2 * $r, 2 * $r, $color);
    }
}

$e = entry(param('id'));
$shot = $e && empty($e['contentNote']) && !empty($e['screenshots']) ? $e['screenshots'][0] : null;
$icon = $e['icon'] ?? null;
if (!function_exists('imagecreatetruecolor') || !($shot || $icon)) {
    header('Location: ' . ($shot ? 'data/' . $shot : 'og-image.png'));
    exit;
}

// drawn at twice the size and halved at the end, for smooth corners
$im = imagecreatetruecolor(2 * WIDTH, 2 * HEIGHT);
$paper = imagecolorallocate($im, 0xf4, 0xf1, 0xe8);
$card = imagecolorallocate($im, 0xff, 0xfd, 0xf7);
$line = imagecolorallocate($im, 0xb9, 0xb2, 0x9e);
$shade = imagecolorallocate($im, 0xdd, 0xd8, 0xc9);
imagefilledrectangle($im, 0, 0, 2 * WIDTH, 2 * HEIGHT, $paper);

$badge = [WIDTH - 260, HEIGHT - 260, 520];   // x, y, size: alone, in the middle
if ($shot && $s = load($shot)) {
    // the middle of it, as wide as the picture: the strip that social sites show of a tall screenshot
    $w = imagesx($s);
    $h = imagesy($s);
    $cw = min($w, $h * WIDTH / HEIGHT);
    $ch = $cw * HEIGHT / WIDTH;
    imagecopyresampled($im, $s, 0, 0, (int)(($w - $cw) / 2), (int)(($h - $ch) / 2), 2 * WIDTH, 2 * HEIGHT, (int)$cw, (int)$ch);
    $badge = [2 * WIDTH - 440, 2 * HEIGHT - 440, 380];   // the lower right corner
}
if ($icon && $i = load($icon)) {
    [$x, $y, $size] = $badge;
    $r = (int)($size / 6);
    rounded($im, $x + 10, $y + 10, $size, $size, $r, $shade);
    rounded($im, $x - 4, $y - 4, $size + 8, $size + 8, $r + 4, $line);
    rounded($im, $x, $y, $size, $size, $r, $card);
    $w = imagesx($i);
    $h = imagesy($i);
    $scale = max(1, 2 * floor($size * 0.76 / max($w, $h) / 2));   // whole pixels, so that it stays sharp
    imagecopyresized($im, $i, (int)($x + ($size - $w * $scale) / 2), (int)($y + ($size - $h * $scale) / 2), 0, 0,
        (int)($w * $scale), (int)($h * $scale), $w, $h);
}

// the catalog's name and logo, in the upper left corner: a picture, so that no font is needed
if ($label = @imagecreatefrompng(site_file('preview-label.png'))) {
    imagecopy($im, $label, 60, 60, 0, 0, imagesx($label), imagesy($label));
}

$out = imagecreatetruecolor(WIDTH, HEIGHT);
imagecopyresampled($out, $im, 0, 0, 0, 0, WIDTH, HEIGHT, 2 * WIDTH, 2 * HEIGHT);
header('Content-Type: image/png');
header('Cache-Control: public, max-age=604800');
imagepng($out, null, 6);
