/* The search among all networks (/search/). A change of a filter brings the filters with their new numbers and the results
   from the server, without loading the page again; the address always is that of the search shown. */
(function () {
  var form = document.getElementById('networksearch');
  var latest = 0, released = Promise.resolve(), renewing = false;
  var sent = asked();                                     // what the filters said when they were last sent, or renewed
  new bootstrap.Tooltip(form, {selector: '[data-bs-toggle="tooltip"]'});

  // Someone who types an age and clicks on a check box changes the age with the press of the button. New filters that came
  // between the press and the release would take the check box away, and the click with it: they wait for the release. If it
  // is the list of types that was pressed, they wait until something was chosen there, or the list was left.
  form.addEventListener('pointerdown', function (event) {
    var list = event.target.closest('select');
    released = new Promise(function (done) {
      (list ? ['change', 'keyup', 'blur'] : ['pointerup', 'pointercancel']).forEach(function (end) {
        (list || window).addEventListener(end, function () { setTimeout(done, 0); }, {once: true});
      });
    });
  });

  function asked() {
    var query = new URLSearchParams();
    new FormData(form).forEach(function (value, name) { if (value.trim()) { query.append(name, value.trim()); } });
    return location.pathname + (query.toString() ? '?' + query : '');
  }

  function put(page, field, text) {
    var open = Array.from(form.querySelectorAll('details[open]'), function (details) { return details.id; });
    var focused = document.activeElement, typed = /^(text|number)$/.test(focused.type) && (focused !== field || focused.value !== text);
    document.querySelectorAll('.tooltip').forEach(function (tooltip) { tooltip.remove(); });
    renewing = true;
    form.innerHTML = page;
    renewing = false;
    sent = asked();
    open.forEach(function (id) { var details = document.getElementById(id); if (details) { details.open = true; } });
    var same = focused.id && document.getElementById(focused.id);
    if (same) {
      if (typed) { same.value = focused.value; }          // written while the answer was on its way: sent when the field is left
      same.focus({preventScroll: true});
    }
  }

  function show(address, visit) {
    var mine = ++latest, page = new URL(address, location.href), part = new URL(page), field = document.activeElement, text = field.value;
    part.searchParams.set('part', 'results');
    form.setAttribute('aria-busy', 'true');
    fetch(part).then(function (answer) {
      if (!answer.ok) { throw new Error(answer.status); }
      return Promise.all([answer.text(), released]);
    }).then(function (found) {
      if (mine !== latest) { return; }                    // the filters were changed again in the meantime
      put(found[0], field, text);
      form.removeAttribute('aria-busy');
      if (visit && page.href !== location.href) { history.pushState(null, '', page); }
      if (visit) { visit(); }
    }).catch(function () { location.href = page; });      // the page itself then says what is wrong
  }

  function stay() {}
  function toTheResults() {
    var results = document.getElementById('results'), top = results.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight / 2) { results.scrollIntoView(); }
  }
  function look() {
    if (renewing || asked() === sent) { return; }
    sent = asked();
    show(sent, stay);
  }

  form.addEventListener('change', look);
  form.addEventListener('focusout', look);
  form.addEventListener('submit', function (event) { event.preventDefault(); sent = asked(); show(sent, toTheResults); });
  form.addEventListener('click', function (event) {
    var link = event.target.closest('a[data-search]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) { return; }
    event.preventDefault();
    show(link.getAttribute('href'), toTheResults);
  });
  window.addEventListener('popstate', function () { show(location.href); });
})();
