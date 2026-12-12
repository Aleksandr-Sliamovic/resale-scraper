(function () {
  var host = location.hostname;
  var isGrailed = /(^|\.)grailed\.com$/.test(host);
  var isSellpy = /(^|\.)sellpy\.(nl|se|de|fi|dk|fr|at|be|pl)$/.test(host);
  if (!isGrailed && !isSellpy) {
    alert('Open a Grailed or Sellpy search page first, then click this bookmark.');
    return;
  }
  var CUR = { '$': 'USD', '€': 'EUR', '£': 'GBP', 'C$': 'CAD', 'A$': 'AUD', '¥': 'JPY' };
  function money(t) {
    if (!t) return [null, null];
    var sym = (t.match(/^[^\d\s]+/) || [''])[0].trim();
    var n = parseFloat(t.replace(/[^\d.,]/g, '').replace(/,(?=\d{3}(\D|$))/g, '').replace(',', '.'));
    return [isNaN(n) ? null : n, CUR[sym] || sym || null];
  }
  var seen = {}, items = [];

  if (isGrailed) {
    // Listings on grailed.com/sold/... are sold items (their price is the sale price).
    var sold = /^\/sold/.test(location.pathname);
    document.querySelectorAll('a[href*="/listings/"]').forEach(function (a) {
      var m = a.getAttribute('href').match(/\/listings\/(\d+)/);
      if (!m || seen[m[1]]) return;
      seen[m[1]] = 1;
      var box = a.parentElement;
      var img = a.querySelector('img');
      var ps = Array.prototype.map.call(a.querySelectorAll('p'), function (p) { return p.innerText.trim(); });
      var spans = a.querySelectorAll('span');
      var q = function (id) { var e = box.querySelector('[data-testid="' + id + '"]'); return e ? e.innerText.trim() : null; };
      var cur = money(q('Current')), orig = money(q('Original'));
      items.push({
        source: 'grailed', id: 'gr-' + m[1], sold: sold,
        title: (img && img.alt) || (spans.length ? spans[spans.length - 1].innerText.trim() : ''),
        brand: ps.length >= 2 ? ps[ps.length - 2] : null,
        size: ps.length >= 1 ? ps[ps.length - 1] : null,
        condition: null, price: cur[0], original_price: orig[0], total_price: null,
        currency: cur[1], favourites: 0,
        photo: img ? img.src.split('?')[0] + '?w=420' : null,
        url: 'https://www.grailed.com' + a.getAttribute('href').split('?')[0]
      });
    });
  } else {
    // Sellpy item tiles: <article data-item-id> with an aria-label "Brand, Type, Maat: 34, 56,00 EUR".
    document.querySelectorAll('article[data-item-id]').forEach(function (art) {
      var id = art.getAttribute('data-item-id');
      if (!/^[A-Za-z0-9]+$/.test(id) || seen[id]) return;
      seen[id] = 1;
      var a = art.querySelector('a[aria-label]');
      var label = a ? a.getAttribute('aria-label') : '';
      var parts = label.split(', ');
      var last = parts.length > 1 ? parts[parts.length - 1] : '';
      var pm = last.match(/([\d.]+(?:,\d+)?)\s*([A-Z]{3})/);
      var price = pm ? parseFloat(pm[1].replace(/\./g, '').replace(',', '.')) : null;
      var size = null;
      parts.forEach(function (p) { var s = p.match(/^[^:]{2,12}:\s*(.+)$/); if (s) size = s[1]; });
      var img = art.querySelector('img');
      items.push({
        source: 'sellpy', id: 'sp-' + id, sold: false,
        title: (img && img.alt) || parts.slice(0, 2).join(' '),
        brand: parts[0] || null, size: size, condition: null,
        price: price, original_price: null, total_price: null,
        currency: pm ? pm[2] : null, favourites: 0,
        photo: img ? img.src : null,
        url: location.origin + '/item/' + id
      });
    });
  }

  var site = isGrailed ? 'Grailed' : 'Sellpy';
  if (!items.length) {
    alert('No ' + site + ' listings found on this page. Scroll until listings appear, then try again.');
    return;
  }
  var payload = JSON.stringify({ resaleScraper: 1, items: items });
  function done() {
    alert('Copied ' + items.length + ' ' + site + (items[0].sold ? ' sold' : '') + ' listings.\n\n' +
          'Switch to Resale Scraper and press Ctrl+V.\n' +
          'Scroll further down here and click again to grab more.');
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(payload).then(done, function () { prompt('Copy this (Ctrl+C), then paste into Resale Scraper:', payload); });
  } else {
    prompt('Copy this (Ctrl+C), then paste into Resale Scraper:', payload);
  }
})();
