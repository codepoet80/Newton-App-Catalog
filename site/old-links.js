/* The catalog used to be one page, with addresses like /#/app/games-windfall.
   Servers never see what follows the #, so links to those are sent on here. */
(function () {
  function sendOn() {
    var m = location.hash.match(/^#\/(app|dev|pkg|browse|wanted)(?:[\/?](.*))?$/);
    if (!m) return;
    var rest = m[2] || '';
    location.replace({ app: 'app.php?id=' + rest, dev: 'dev.php?sig=' + rest, pkg: 'pkg.php?sha1=' + rest,
      browse: 'browse.php' + (rest ? '?' + rest : ''), wanted: 'wanted.php' }[m[1]]);
  }
  sendOn();
  window.onhashchange = sendOn;   // a link pasted while on the home page
})();
