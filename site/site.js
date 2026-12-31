/* Conveniences only: every page works without this file. */
(function () {
  'use strict';
  if (!document.querySelectorAll || !window.addEventListener) return;
  var each = function (list, f) { Array.prototype.forEach.call(list, f); };

  // The list: results as you type or choose, without pressing Search.
  var form = document.getElementById('filters');
  if (form && window.DOMParser && window.history && history.replaceState && window.encodeURIComponent) {
    var timer = null, request = null;
    var address = function () {
      var parts = [];
      each(form.elements, function (el) {
        var v = el.name && el.value.replace(/^\s+|\s+$/g, '');
        if (v) parts.push(el.name + '=' + encodeURIComponent(v));
      });
      return 'browse.php' + (parts.length ? '?' + parts.join('&') : '');
    };
    var update = function () {
      var url = address();
      clearTimeout(timer);
      if (request) request.abort();
      request = new XMLHttpRequest();
      request.open('GET', url);
      request.onload = function () {
        var page = this.status === 200 && new DOMParser().parseFromString(this.responseText, 'text/html');
        var fresh = page && page.getElementById('results');
        if (!fresh) { location.href = url; return; }
        document.getElementById('results').innerHTML = fresh.innerHTML;
        document.title = page.title;
        history.replaceState(null, '', url);
      };
      request.onerror = function () { location.href = url; };
      request.send();
    };
    form.addEventListener('submit', function (ev) { ev.preventDefault(); update(); });
    each(form.elements, function (el) {
      if (!el.name) return;
      el.addEventListener(el.name === 'q' ? 'input' : 'change', function () {
        clearTimeout(timer);
        timer = setTimeout(update, el.name === 'q' ? 250 : 0);
      });
    });
  }

  // The home page's rows: arrows, when the row is wider than the screen.
  each(document.querySelectorAll('.row'), function (row) {
    var strip = row.querySelector('.strip');
    if (!(window.CSS && CSS.supports && CSS.supports('display', 'grid'))) strip.className += ' line';
    var nav = document.createElement('span');
    nav.className = 'row-nav';
    nav.innerHTML = '<button type="button" aria-label="Scroll left">&#8249;</button>' +
      '<button type="button" aria-label="Scroll right">&#8250;</button>';
    row.querySelector('.row-head').appendChild(nav);
    var buttons = nav.children;
    each(buttons, function (b, i) {
      b.onclick = function () {
        var by = (i ? 0.9 : -0.9) * strip.clientWidth;
        if (strip.scrollBy && 'scrollBehavior' in strip.style) strip.scrollBy({ left: by, behavior: 'smooth' });
        else strip.scrollLeft += by;
      };
    });
    function update() {
      var max = strip.scrollWidth - strip.clientWidth;
      nav.hidden = max <= 1;
      buttons[0].disabled = strip.scrollLeft <= 1;
      buttons[1].disabled = strip.scrollLeft >= max - 1;
    }
    strip.addEventListener('scroll', update);
    window.addEventListener('resize', update);
    update();
  });

  // A screenshot with a content note: shown in place, not on its own page.
  each(document.querySelectorAll('a.reveal'), function (a) {
    a.onclick = function () {
      var img = document.createElement('img');
      img.src = a.href;
      img.alt = 'screenshot';
      a.parentNode.replaceChild(img, a);
      return false;
    };
  });
})();
