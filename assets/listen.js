// Listening mode: takes out of the page whatever a read-aloud voice would stumble on.
// Nothing is deleted from the docs. "Show code" brings the full page back.
(function () {
  var doc = document.getElementById('doc'), btn = document.getElementById('mode');
  if (!doc || !btn) return;
  try { localStorage.setItem('last', JSON.stringify({ url: location.pathname, title: document.title })); } catch (e) {}

  var listening = true;
  try { listening = localStorage.getItem('listen') !== 'off'; } catch (e) {}

  var hide = [].slice.call(doc.querySelectorAll('pre, table, hr, img'));
  // "Related" and "Sources" sections are for eyes: hide from the heading to the next same-level heading.
  doc.querySelectorAll('h2').forEach(function (h) {
    if (!/^(related|sources|references|further reading)/i.test(h.textContent.trim())) return;
    for (var n = h; n && (n === h || n.tagName !== 'H2'); n = n.nextElementSibling) hide.push(n);
  });

  var say = [
    [/\s*(→|⇒|->|=>)\s*/g, ', then '], [/\s*(←|<-)\s*/g, ', from '], [/\s*(↔|<->)\s*/g, ' and '],
    [/(^|[\s(])[~≈]\s?(?=\d)/g, '$1about '], [/\s*≥\s*/g, ' at least '], [/\s*≤\s*/g, ' at most '],
    [/\s*≠\s*/g, ' is not '], [/(\d)\s*×\s*(?=\d)/g, '$1 times '], [/(\d)\s*×/g, '$1 times'],
    [/\s&\s/g, ' and '], [/\s·\s/g, ', '], [/§\s*/g, 'section '],
    [/[\u2600-\u27BF\uFE0F]|[\uD83C-\uD83E][\uDC00-\uDFFF]/g, '']
  ];
  var texts = [], walk = document.createTreeWalker(doc, NodeFilter.SHOW_TEXT), t;
  while ((t = walk.nextNode())) {
    if (t.parentElement.closest('pre, table, code')) continue;
    var s = t.nodeValue;
    say.forEach(function (r) { s = s.replace(r[0], r[1]); });
    if (s !== t.nodeValue) texts.push([t, t.nodeValue, s]);
  }

  // A file path in the text ("../system-design/caching.md") is read as just the topic name.
  doc.querySelectorAll('code').forEach(function (c) {
    var m = !c.closest('pre') && c.textContent.match(/([^\/]+)\.md$/);
    if (m) texts.push([c.firstChild, c.textContent, m[1].replace(/[_-]+/g, ' ')]);
  });

  function apply() {
    hide.forEach(function (el) { el.hidden = listening; });
    texts.forEach(function (x) { x[0].nodeValue = listening ? x[2] : x[1]; });
    btn.textContent = listening ? 'Show code' : 'Listening mode';
  }
  btn.hidden = false;
  btn.addEventListener('click', function () {
    listening = !listening;
    try { localStorage.setItem('listen', listening ? 'on' : 'off'); } catch (e) {}
    apply();
  });
  apply();
})();
