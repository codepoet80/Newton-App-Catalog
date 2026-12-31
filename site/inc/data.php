<?php
/* The catalog's data for the pages.

   data/catalog.json is 11 MB: too much to read for every page. So the first
   page asked for after a change (a git pull, an edit) reads it once, with
   emulator.json and real-newton.json, and keeps what the pages need as small
   files in the server's temporary folder:

     meta     counts and names, for the home page and the filters
     list     one short row per entry, in title order
     search   the text to search, in the same order
     where    entry id => where the entry lies in "entries"
     packages SHA-1 => ids of the entries that have the package
     entries  the full entries, one JSON text per line

   Nothing has to be built or cleared by hand. */

const KINDS = [
    'application' => 'Application', 'book' => 'Book', 'extension' => 'Extension', 'driver' => 'Driver',
    'font' => 'Font', 'dictionary' => 'Dictionary', 'data' => 'Data', 'document' => 'Document',
    'desktop' => 'Desktop software', 'source' => 'Source code', 'disc' => 'Disk or CD', 'other' => 'Other',
];
const DEVICES = [
    'mp100' => 'MessagePad 100–130 (1.x)',
    'mp120_20' => 'MessagePad 120/130 (2.0)',
    'mp2000' => 'MessagePad 2000/2100',
    'emate' => 'eMate 300',
];
const ROLES = [
    'registration' => 'registration helper', 'remover' => 'remover', 'unlocker' => 'unlocker', 'runtime' => 'runtime',
    'installer' => 'installer', 'manual' => 'manual', 'font' => 'font', 'part' => 'part', 'alt' => 'alt',
];
// Filters for finding entries that need a hand (see curation()).
const CURATION = [
    'noIcon' => 'No icon (Newton default shown)',
    'sharedIcon' => 'Icon shared by 10+ entries',
    'noScreenshot' => 'No screenshot',
    'noRun' => 'Does not open in the emulator',
    'notTried' => 'Not tried in the emulator',
    'installFailed' => 'Did not install',
    'messages' => 'Said something when installed or opened',
    'damaged' => 'Damaged in the archive',
    'noDescription' => 'No description',
    'noCompat' => 'Compatibility unknown',
    'curated' => 'Already curated',
];
const PARTS = ['meta', 'list', 'search', 'where', 'packages'];

function site_file(string $path): string { return dirname(__DIR__) . '/' . $path; }

function read_json(string $path): ?array {
    $text = @file_get_contents($path);
    $data = $text === false ? null : json_decode($text, true);
    return is_array($data) ? $data : null;
}

function lower(string $s): string {
    return function_exists('mb_strtolower') ? mb_strtolower($s, 'UTF-8') : strtolower($s);
}

/* A part of the prepared data (see the top). */
function catalog(string $part): array {
    static $loaded = [];
    if (!isset($loaded[$part])) {
        $data = read_json(cache_path($part));
        if ($data === null) {
            $loaded = prepare() + $loaded;
        } else {
            $loaded[$part] = $data;
        }
    }
    return $loaded[$part];
}

/* The full entry, or null. Its formerIds find it too. */
function entry(string $id): ?array {
    $at = catalog('where')[$id] ?? null;
    if (!$at) return null;
    if (isset($GLOBALS['unsaved_entries'])) {   // the temporary folder can't be written to
        return json_decode($GLOBALS['unsaved_entries'][$at[0]], true);
    }
    $f = @fopen(cache_path('entries'), 'rb');
    if (!$f) return null;
    fseek($f, $at[0]);
    $line = stream_get_contents($f, $at[1]);
    fclose($f);
    $e = json_decode((string)$line, true);
    return is_array($e) ? $e : null;
}

function cache_dir(): string {
    return rtrim(sys_get_temp_dir(), '/') . '/newton-catalog-' . md5(__DIR__);
}

/* The files are named after the state of the data they were made from. */
function cache_path(string $part): string {
    static $stamp = null;
    if ($stamp === null) {
        $of = '';
        foreach ([site_file('data/catalog.json'), site_file('data/emulator.json'), site_file('data/real-newton.json'), __FILE__] as $f) {
            $of .= @filemtime($f) . '-' . @filesize($f) . ' ';
        }
        $stamp = substr(md5($of), 0, 12);
    }
    return cache_dir() . '/' . $stamp . '-' . $part . '.json';
}

/* Reads the big files and saves the parts; returns them (without entries). */
function prepare(): array {
    $dir = cache_dir();
    if (!is_dir($dir)) @mkdir($dir, 0700);
    $lock = @fopen($dir . '/lock', 'c');
    if ($lock) {
        flock($lock, LOCK_EX);
        $parts = [];   // another request may have done it while this one waited
        foreach (PARTS as $p) $parts[$p] = read_json(cache_path($p));
        if (!in_array(null, $parts, true) && is_file(cache_path('entries'))) return $parts;
    }

    $data = read_json(site_file('data/catalog.json'));
    if (!$data) {   // half way through an update
        http_response_code(503);
        header('Retry-After: 30');
        header('Content-Type: text/plain; charset=utf-8');
        exit("The catalog is being updated. Please try again in a minute.\n");
    }
    [$parts, $lines] = digest($data,
        read_json(site_file('data/emulator.json')) ?? [],
        read_json(site_file('data/real-newton.json')) ?? []);

    $where = [];
    $offset = 0;
    foreach ($lines as $i => $line) {
        $where[$i] = [$offset, strlen($line)];
        $offset += strlen($line) + 1;
    }
    $saved = $parts;
    foreach ($saved['where'] as $id => $at) $saved['where'][$id] = $where[$at[0]];
    $ok = (bool)$lock && save(cache_path('entries'), implode("\n", $lines) . "\n");
    foreach (PARTS as $p) $ok = $ok && save(cache_path($p), to_json($saved[$p]));
    if (!$ok) {
        error_log('Newton App Catalog: cannot write to ' . $dir . ', so every page reads the whole catalog');
        $GLOBALS['unsaved_entries'] = $lines;
        return $parts;
    }
    // what was made from older data; a page being served may still be reading the last of it
    foreach (glob($dir . '/*.json') ?: [] as $f) {
        if (strpos($f, substr(cache_path(''), 0, -5)) !== 0 && filemtime($f) < time() - 60) @unlink($f);
    }
    return $saved;
}

function save(string $path, string $text): bool {
    $tmp = $path . '.' . getmypid();
    return @file_put_contents($tmp, $text) === strlen($text) && @rename($tmp, $path);
}

function to_json($x): string {
    return (string)json_encode($x, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
}

function digest(array $data, array $runs, array $tests): array {
    $entries = $data['entries'];
    $names = $data['developers'] ?? [];
    unset($data);
    $sort = [];
    foreach ($entries as $i => $e) {
        $sort[$i] = preg_replace('/^[^a-z0-9]+/', '', lower($e['title']));
    }
    asort($sort, SORT_STRING);

    $title = $bySha = $developers = [];
    foreach (array_keys($sort) as $i) {
        $e = $entries[$i];
        $title[$e['id']] = $e['title'];
        foreach ($e['packages'] ?? [] as $p) $bySha[$p['sha1']][$e['id']] = 1;
    }
    $bySha = array_map(function ($ids) { return array_map('strval', array_keys($ids)); }, $bySha);
    $link = function ($id) use ($title) { return isset($title[$id]) ? [$id, $title[$id]] : [null, $id]; };

    $list = $search = $where = $lines = [];
    $count = ['kinds' => [], 'categories' => [], 'curation' => array_fill_keys(array_keys(CURATION), 0),
        'roles' => [], 'added' => 0, 'opened' => 0, 'wanted' => 0];
    foreach (array_keys($sort) as $i) {
        $e = $entries[$i];
        $id = $e['id'];
        $packages = $e['packages'] ?? [];

        // emulator.json: what happened when the app ran in Einstein
        if ($r = $runs[$id] ?? null) {
            $e['run'] = $r;
            // curated.json's own screenshots come first
            if (!empty($r['screenshot']) && !empty($r['opened']) && !isset($e['screenshots'])) $e['screenshots'] = [$r['screenshot']];
            if (!empty($e['compat']) && !empty($r['opened'])) $e['compat']['tested'] = ['mp2000' => true];
        }
        // real-newton.json: the same on a real Newton, for apps the emulator could not open
        if ($r = $tests[$id] ?? null) {
            $e['real'] = $r;
            if (!empty($r['opened'])) {
                if (!empty($r['screenshot']) && empty($e['screenshots'])) $e['screenshots'] = [$r['screenshot']];
                if (!empty($e['compat'])) $e['compat']['tested'][$r['badge']] = true;
            }
        }

        $row = ['id' => $id, 'title' => $e['title'], 'kind' => $e['kind'], 'category' => $e['category'][0]];
        foreach (['icon', 'alsoIn', 'origin', 'addedOn', 'firstPublished'] as $k) if (!empty($e[$k])) $row[$k] = $e[$k];
        $text = $e['description'] ?? '';
        if ($text === '') $text = $e['summary'] ?? '';
        if ($text !== '') $row['text'] = $text;
        if (!empty($e['screenshots']) && empty($e['contentNote'])) $row['shot'] = $e['screenshots'][0];
        $c = $e['compat'] ?? [];
        if (!empty($c['minOS'])) $row['minOS'] = $c['minOS'];
        $row['runs'] = array_values(array_filter(array_keys(DEVICES), function ($d) use ($c) { return !empty($c[$d]); }));
        if (!empty($c['tested'])) $row['tested'] = !empty($e['run']['opened']) ? 'Opened in the emulator' : 'Opened on a real Newton';
        $others = $roles = [];
        foreach ($packages as $p) {
            $role = $p['role'] ?? '';
            if ($role !== '') $roles[$role] = 1;
            if ($role !== 'main') $others[] = [$p['name'], $role];
        }
        if ($others) $row['others'] = $others;
        if ($cur = curation($e)) $row['curation'] = $cur;
        foreach ($e['signatures'] ?? [] as $s) if (isset($names[$s])) $row['by'][] = $s;
        $list[] = $row;

        $search[] = lower(implode(' ', array_merge(
            [$e['title'], $e['folder'], $e['path'], $e['summary'] ?? '', $e['description'] ?? ''], $e['appSymbols'] ?? [],
            array_map(function ($p) { return $p['name'] . ' ' . ($p['copyright'] ?? ''); }, $packages))));

        $count['kinds'][$e['kind']] = ($count['kinds'][$e['kind']] ?? 0) + 1;
        $count['categories'][$row['category']] = ($count['categories'][$row['category']] ?? 0) + 1;
        foreach ($cur as $k) $count['curation'][$k]++;
        foreach (array_diff(array_keys($roles), ['main', 'part', 'alt']) as $k) $count['roles'][$k] = ($count['roles'][$k] ?? 0) + 1;
        if (($e['origin'] ?? '') === 'added') $count['added']++;
        if (!empty($e['run']['opened'])) $count['opened']++;
        if (in_array('damaged', $cur, true)) $count['wanted']++;

        // what the entry's page says about other entries
        foreach (['requires', 'requiredBy'] as $k) if (!empty($e[$k])) $e[$k] = array_map($link, $e[$k]);
        foreach ($e['signatures'] ?? [] as $k => $s) $e['signatures'][$k] = [$s, $names[$s] ?? null];
        foreach ($packages as $k => $p) {
            $also = array_values(array_diff($bySha[$p['sha1']], [$id]));
            if ($also) $e['packages'][$k]['also'] = [count($also), array_map($link, array_slice($also, 0, 8))];
        }
        unset($e['docs'], $e['summary'], $e['images'], $e['archives'], $e['notPackages']);   // in entries/<id>.json, or not shown
        $at = [count($lines)];
        $where[$id] = $at;
        foreach ($e['formerIds'] ?? [] as $old) $where[$old] = $at;
        $lines[] = to_json($e);
        $entries[$i] = null;
    }
    ksort($count['kinds'], SORT_STRING);
    arsort($count['categories']);
    arsort($count['roles']);
    $meta = $count + ['total' => count($list), 'developers' => $names];
    return [['meta' => $meta, 'list' => $list, 'search' => $search, 'where' => $where, 'packages' => $bySha], $lines];
}

/* The CURATION filters an entry comes under. */
function curation(array $e): array {
    $packages = $e['packages'] ?? [];
    $run = $e['run'] ?? null;
    $runnable = ($e['kind'] === 'application' || $e['kind'] === 'book') && $packages;
    $notInstalled = array_filter($run['installs'] ?? [], function ($i) { return empty($i['installed']); });
    return array_keys(array_filter([
        'noIcon' => empty($e['icon']),
        'sharedIcon' => !empty($e['icon']) && !empty($e['genericIcon']),
        'noScreenshot' => $runnable && empty($e['screenshots']),
        'noRun' => $runnable && $run && empty($run['opened']),
        'notTried' => $runnable && !$run,
        'installFailed' => !empty($run['installErrors']) || $notInstalled,
        'messages' => !empty($run['messages']),
        'damaged' => array_filter($packages, function ($p) { return !empty($p['damaged']); }),
        'noDescription' => empty($e['summary']) && empty($e['curatedDescription']),
        'noCompat' => $packages && empty($e['compat']),
        'curated' => !empty($e['curated']),
    ]));
}
