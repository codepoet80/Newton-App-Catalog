<?php
/* What every page shares: the frame around it, and tiles, icons and links. */
require __DIR__ . '/data.php';

const SITE = 'https://www.newtonarchive.org/';   // for link previews, which need whole addresses
const NAME = 'Newton App Catalog';
const ABOUT = 'Visually explore the United Network of Newton Archives: nearly every program, book and font made for Apple’s Newton, plus new packages from Newton Archive. Each is described, searchable, and tested in an emulator.';

function esc($s): string { return htmlspecialchars((string)$s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); }

/* A parameter from the address, always a string. */
function param(string $name): string {
    $v = $_GET[$name] ?? $_GET['amp;' . $name] ?? '';   // amp;: Courier asks for a link just as it is written
    return is_string($v) ? trim($v) : '';
}

/* A Newton's browser (Courier, Oboe, NetHopper, Newt's Cape): it gets the same
   pages with shorter lists, a plain search box, and pictures it can show. */
function newton(): bool {
    return no_forms() || preg_match('/Newton|NetHopper|Newt.?s ?Cape/i', $_SERVER['HTTP_USER_AGENT']);
}

/* Courier, on the Newton, has no forms. It doesn't say what it is, but
   everything else does. */
function no_forms(): bool { return ($_SERVER['HTTP_USER_AGENT'] ?? '') === ''; }

function is_oboe(): bool { return strpos($_SERVER['HTTP_USER_AGENT'] ?? '', 'Oboe') !== false; }

/* The last step for every page, for the oldest browsers:
   - letters outside ASCII as numbers, which they know better than UTF-8
   - whole paths in links, as Courier follows no others
   - a line break at the end of headings and blocks, for Courier
   - the length up front: Cloudflare may cut the connection right after the last
     byte, and without it a Newton can't tell that it has the whole page */
function finish(string $html): string {
    $base = rtrim(str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'] ?? '/')), '/') . '/';
    $html = preg_replace('/ (href|action)="(?:\.\/|(?=(?:app|browse|dev|install|pkg|wanted)\.php|data\/))/', ' $1="' . $base, $html) ?? $html;
    if (no_forms()) $html = preg_replace(['/<\/(h1|h2|summary)>/', '/(?<!<br>|<\/p>|<\/div>|\s)(\s*<\/div>)/'], ['<br></$1>', '<br>$1'], $html) ?? $html;
    if (newton()) $html = for_newton($html, $base);
    if (no_forms()) {
        /* Courier keeps the pages it has shown, and tells them apart by the first
           39 characters of the address only: a link starts with a code of its own,
           /?1a2b3c4/app.php?id=..., which index.php takes off again. */
        $html = preg_replace_callback('/ href="' . preg_quote($base, '/') . '((?:app|browse|dev|pkg)\.php\?[^"]+)"/', function ($m) use ($base) {
            $to = html_entity_decode($m[1], ENT_QUOTES);
            return ' href="' . $base . '?' . str_pad(base_convert(substr(md5($to), 0, 9), 16, 36), 7, '0', STR_PAD_LEFT) . '/' . $to . '"';
        }, $html) ?? $html;
        // nor does it decode &amp; in one
        $html = preg_replace_callback('/ href="[^"]*&amp;[^"]*"/', function ($m) { return str_replace('&amp;', '&', $m[0]); }, $html) ?? $html;
    }
    if (function_exists('mb_encode_numericentity')) $html = mb_encode_numericentity($html, [0x80, 0x10FFFF, 0, 0x1FFFFF], 'UTF-8');
    send_length(strlen($html));
    return $html;
}

function send_length(int $n): void {
    if (headers_sent() || ini_get('zlib.output_compression')) return;
    header('Content-Length: ' . $n);
    // keeps Cloudflare from changing it on the way, which loses the length
    if (newton()) header('Cache-Control: no-transform');
    // and nginx, which compresses text/html and nothing else unless told to; Oboe takes this type as well
    if (is_oboe() && !preg_grep('/^Content-Type: image/i', headers_list())) header('Content-Type: application/xhtml+xml; charset=utf-8');
}

function for_newton(string $html, string $base): string {
    $html = strtr($html, ['&larr; ' => '', ' &rarr;' => '', '×' => 'x', 'type="search"' => 'type="text"']);
    $html = preg_replace('/<button type="submit">([^<]*)<\/button>/', '<input type="submit" value="$1">', $html) ?? $html;
    // only the title is the link: Oboe drops a link that holds blocks
    $html = preg_replace_callback('/<a class="(?:tile|card)"( href="[^"]+")>(.*?)<\/a>/s', function ($m) {
        if (!preg_match('/<div class="(?:card-)?title">(.*?)<br><\/div>(.*)$/s', $m[2], $x)) return $m[0];
        $rest = preg_replace(['/<img [^>]*alt="tested"[^>]*>/', '/<\/(?:div|p)>/', '/<[^>]*>/', '/\s*\n\s*/'], ['tested', "\n", '', "\n"], $x[2]);
        return '<p><a' . $m[1] . '>' . trim(strip_tags($x[1])) . '</a><br>' . str_replace("\n", '<br>', trim($rest)) . '</p>';
    }, $html) ?? $html;
    // Oboe reads none of these, and a real Newton has little memory to spare
    if (is_oboe()) $html = preg_replace('/<(?:meta|link) [^>]*>\n?|<script [^>]*><\/script>\n?|<!DOCTYPE html>\n/', '', $html) ?? $html;
    // Oboe shows small GIFs only, and one to a page: an entry's icon, or a screenshot on a page of its own
    return preg_replace_callback('/<img [^>]*>/', function ($m) use ($base) {
        if (strpos($m[0], 'alt="tested"')) return 'tested';
        if (preg_match('/src="data\/((?:screenshots|icons)\/[^"]+)".* alt="(screenshot|photo|)"/', $m[0], $x)) {
            return '<img src="' . $base . 'gif.php?f=' . $x[1] . '" alt="' . $x[2] . '"><br>';
        }
        return preg_match('/src="data\/media\/.* title="([^"]+)"/', $m[0], $x) ? $x[1] . '<br>' : '';
    }, $html) ?? $html;
}

/* style.css?v=..., so that a changed file is fetched again */
function asset(string $file): string { return $file . '?v=' . @filemtime(site_file($file)); }

/* The top of a page. $page: title, description, path (its address), and for a
   link preview image (under the site), its size and alt, and noindex. */
function page_top(array $page = []): void {
    header('Content-Type: text/html; charset=utf-8');
    ob_start('finish');
    $name = $page['title'] ?? NAME;
    $title = $name === NAME ? NAME : $name . ' - ' . NAME;
    $about = $page['description'] ?? ABOUT;
    $url = SITE . ($page['path'] ?? '');
    $image = $page['image'] ?? null;
    $size = $page['size'] ?? ($image ? @getimagesize(site_file($image)) : [1200, 630]);
    $alt = $image ? $page['alt'] : 'The Newton App Catalog: a MessagePad logo beside screenshots of Super Newtris, Deep Green chess and Lathe';
    $tags = ['og:type' => 'website', 'og:site_name' => NAME, 'og:title' => $name, 'og:description' => $about, 'og:url' => $url,
        'og:image' => SITE . ($image ?? 'og-image.png')];
    if ($size) $tags += ['og:image:width' => $size[0], 'og:image:height' => $size[1]];
    $tags['og:image:alt'] = $alt;
    ?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title><?= esc($title) ?></title>
<meta name="description" content="<?= esc($about) ?>">
<?php if (!empty($page['noindex'])): ?>
<meta name="robots" content="noindex">
<?php else: ?>
<link rel="canonical" href="<?= esc($url) ?>">
<?php endif ?>
<meta name="theme-color" content="#1d1d1b">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<?php foreach ($tags as $k => $v): ?>
<meta property="<?= $k ?>" content="<?= esc($v) ?>">
<?php endforeach ?>
<meta name="twitter:card" content="<?= $size && $size[0] >= 1200 ? 'summary_large_image' : 'summary' ?>">
<link rel="icon" href="favicon.ico" sizes="32x32">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="<?= asset('style.css') ?>">
<?php if (!empty($page['home'])): ?>
<script src="<?= asset('old-links.js') ?>"></script>
<?php endif ?>
</head>
<body>
<header>
  <a href="./" class="brand"><img src="logo.png" alt="" class="logo" width="26" height="26"> Newton App Catalog</a>
<?php if (!newton()): ?>
  <span class="tagline">Software for the Apple Newton</span>
<?php endif ?>
  <span class="navlinks"><a href="browse.php" class="navlink">Browse</a>
  <a href="wanted.php" class="navlink">Wanted (<?= catalog('meta')['wanted'] ?>)</a></span>
</header>
<?php
}

function page_bottom(): void {
    if (newton()) {
        echo "</body>\n</html>\n";
        return;
    }
    ?>
<footer>
  Packages and documents are from UNNA, the United Network of Newton Archives, at <a href="http://www.unna.org/">unna.org</a>
  (a 2006 snapshot, and files added there since), and software added since. Compatibility is
  inferred from each package unless marked as tested.
</footer>
<script src="<?= asset('site.js') ?>"></script>
</body>
</html>
<?php
}

function not_found(string $what): void {
    http_response_code(404);
    page_top(['title' => 'Not found', 'noindex' => true]);
    echo '<main><div id="detail">', back_link(), '<h1>Not found</h1><p>', esc($what), '</p></div></main>';
    page_bottom();
    exit;
}

/* "All software", or the filtered list the reader came from. */
function back_link(): string {
    $from = parse_url($_SERVER['HTTP_REFERER'] ?? '') ?: [];
    $here = preg_replace('/:\d+$/', '', $_SERVER['HTTP_HOST'] ?? '');
    $list = ($from['host'] ?? '') === $here && basename($from['path'] ?? '') === 'browse.php' && !empty($from['query']);
    return '<a class="back" href="browse.php' . ($list ? '?' . esc($from['query']) : '') . '">&larr; ' .
        ($list ? 'Back to the list' : 'All software') . '</a>';
}

function entry_url(string $id): string { return 'app.php?id=' . rawurlencode($id); }
function plural(int $n, string $one, string $many): string { return $n . ' ' . ($n === 1 ? $one : $many); }

/* width="..." height="..." for a picture, scaled down to fit in a box: the
   browsers that don't get their sizes from style.css (Netscape) need them. */
function dims(string $file, int $width, int $height): string {
    $size = @getimagesize(site_file($file));
    if (!$size || !$size[0] || !$size[1]) return '';
    $scale = min(1, $width / $size[0], $height / $size[1]);
    return ' width="' . max(1, round($size[0] * $scale)) . '" height="' . max(1, round($size[1] * $scale)) . '"';
}

/* Without an icon of its own, the one the Newton draws for it in Extras: an
   open book for a book, a package for anything else. What is not for the
   Newton itself gets a picture of what it is. */
function icon(array $e, string $class = ''): string {
    [$w, $h] = $class === 'small' ? [20, 20] : [60, 42];
    if (!empty($e['icon'])) return '<img class="icon ' . $class . '" src="data/' . esc($e['icon']) . '"' . dims('data/' . $e['icon'], $w, $h) . ' alt="" loading="lazy" decoding="async">';
    $own = in_array($e['kind'], ['book', 'document', 'desktop', 'source', 'disc'], true);
    $title = $e['kind'] === 'document' ? 'Documents only' :
        ($own && $e['kind'] !== 'book' ? KINDS[$e['kind']] : 'No icon of its own: the Newton shows this one');
    return '<img class="icon default ' . $class . '" src="icons/' . ($own ? $e['kind'] : 'package') . '.png"' . dims('icons/' . ($own ? $e['kind'] : 'package') . '.png', $w, $h) . ' alt="" title="' . $title . '" loading="lazy">';
}

/* $q, $role: the search and the "includes" filter, to name the package that
   matched when the title did not. */
function tile(array $e, string $q = '', string $role = ''): string {
    $matched = null;
    if ($q !== '' && strpos(lower($e['title']), lower($q)) === false) {
        foreach ($e['others'] ?? [] as $p) {
            if ($role !== '' ? $p[1] === $role : strpos(lower($p[0]), lower($q)) !== false) { $matched = $p; break; }
        }
    }
    return '<a class="tile" href="' . entry_url($e['id']) . '"><div class="picture">' . icon($e) . '</div>' .
        '<div class="title">' . esc($e['title']) . (($e['firstPublished'] ?? 0) >= 2026 ?
            ' <span class="added" title="First published in ' . esc($e['firstPublished']) . '">new</span>' : '') . '<br></div>' .
        ($matched ? '<div class="matched">includes ' . esc($matched[0]) .
            ($matched[1] !== '' && $matched[1] !== 'part' ? ' (' . esc(ROLES[$matched[1]] ?? $matched[1]) . ')' : '') . '<br></div>' : '') .
        '<div class="sub">' . esc(KINDS[$e['kind']] ?? $e['kind']) . (isset($e['minOS']) ? ' · ' . esc($e['minOS']) . '+' : '') .
        (isset($e['tested']) ? ' · <img src="icons/tested.png" class="check" width="11" height="11" alt="tested" title="' . esc($e['tested']) . '">' : '') . "<br></div></a>\n";
}

function size_text($n): string {
    return $n >= 1048576 ? number_format($n / 1048576, 1) . ' MB' : ($n >= 1024 ? round($n / 1024) . ' KB' : $n . ' bytes');
}

// release: from the folder's name, where one entry holds several versions
function version(array $p): string { return (string)(($p['release'] ?? '') ?: (($p['version'] ?? '') ?: '')); }

/* A package or document, served from the package host (Azure) when there is one.
   packageHost is plain HTTP, for Newtons; a page loaded over HTTPS takes the
   same files over HTTPS, as browsers block plain downloads from it. Behind a
   proxy (Cloudflare) that says nothing, "//host" leaves it to the browser. */
function file_url(string $path): string {
    static $host = null;
    if ($host === null) {
        $host = rtrim((read_json(site_file('config.json')) ?? [])['packageHost'] ?? '', '/');
        $proxy = strtolower($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '');
        if ($proxy === '' && preg_match('/"scheme":"(https?)"/', $_SERVER['HTTP_CF_VISITOR'] ?? '', $m)) $proxy = $m[1];
        if ($proxy === '' && !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') $proxy = 'https';
        if (newton()) $proxy = 'http';
        if ($proxy === 'https' || $proxy !== 'http') $host = preg_replace('/^http:/', $proxy === 'https' ? 'https:' : '', $host);
    }
    return $host === '' ? 'data/' . $path : $host . '/' . $path;
}
