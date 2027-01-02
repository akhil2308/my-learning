// Home page: search, remember which topics are open, and link back to the last doc read.
(function () {
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  var topics = [].slice.call(document.querySelectorAll('details'));
  var open = (get('open') || '').split(',');
  var searching = false;
  topics.forEach(function (d) {
    d.open = open.indexOf(d.id) >= 0 || location.hash === '#' + d.id;
    d.addEventListener('toggle', function () {
      if (searching) return;
      open = topics.filter(function (x) { return x.open; }).map(function (x) { return x.id; });
      set('open', open.join(','));
    });
  });

  document.getElementById('q').addEventListener('input', function () {
    var q = this.value.trim().toLowerCase();
    searching = q !== '';
    topics.forEach(function (d) {
      var any = false;
      d.querySelectorAll('.group').forEach(function (g) {
        var some = false;
        g.querySelectorAll('li').forEach(function (li) {
          li.hidden = li.textContent.toLowerCase().indexOf(q) < 0;
          if (!li.hidden) some = true;
        });
        g.hidden = !some;
        any = any || some;
      });
      d.hidden = !any;
      d.open = searching ? any : open.indexOf(d.id) >= 0;
    });
  });

  window.addEventListener('hashchange', function () {
    var d = document.getElementById(location.hash.slice(1));
    if (d) d.open = true;
  });

  var last = get('last');
  if (last) {
    try {
      var doc = JSON.parse(last), box = document.getElementById('resume'), a = box.querySelector('a');
      a.href = doc.url;
      a.textContent = 'Continue: ' + doc.title;
      box.hidden = false;
    } catch (e) {}
  }
})();
