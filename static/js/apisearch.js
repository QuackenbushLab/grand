// The search bar of the API page (/redoc/).  It looks for the words in the address, the title and the text of the endpoints and in the
// names and the texts of their parameters and of the fields of their answers, all read from the description that ReDoc shows.
(function () {
  'use strict';

  var input = document.getElementById('apisearch');
  var found = document.getElementById('apifound');
  var endpoints = null;      // read when the field is first used

  // a text without its Markdown
  function plain(text) { return (text || '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*]/g, ''); }

  // [name, text] of the fields of a schema, with those of the rows of its lists
  function fields(schema, spec, seen) {
    if (!schema) { return []; }
    if (schema.$ref) {
      if (seen.indexOf(schema.$ref) >= 0) { return []; }
      return fields(spec.definitions[schema.$ref.split('/').pop()], spec, seen.concat(schema.$ref));
    }
    if (schema.items) { return fields(schema.items, spec, seen); }
    return Object.keys(schema.properties || {}).reduce(function (all, name) {
      var field = schema.properties[name];
      return all.concat([[name, plain(field.description)]], fields(field, spec, seen));
    }, []);
  }

  function read(spec) {
    var list = [];
    Object.keys(spec.paths).forEach(function (path) {
      var shared = spec.paths[path].parameters || [];
      ['get', 'post'].forEach(function (method) {
        var endpoint = spec.paths[path][method];
        if (!endpoint) { return; }
        var parts = [];
        shared.concat(endpoint.parameters).forEach(function (parameter) {
          if (parameter.in === 'body') {
            fields(parameter.schema, spec, []).forEach(function (field) { parts.push(['parameter'].concat(field)); });
          } else {
            parts.push(['parameter', parameter.name, plain(parameter.description)]);
          }
        });
        fields((endpoint.responses['200'] || {}).schema, spec, []).forEach(function (field) { parts.push(['answer'].concat(field)); });
        list.push({
          method: method, path: spec.basePath.replace(/\/$/, '') + path, title: endpoint.summary || endpoint.operationId,
          text: plain(endpoint.description), parts: parts, link: '#tag/' + endpoint.tags[0] + '/operation/' + endpoint.operationId
        });
      });
    });
    return list;
  }

  function has(text, word) { return text.toLowerCase().indexOf(word) >= 0; }

  // The endpoints with every word, the best first: a word in the address or the title counts more than one in the name of a
  // parameter or a field, and this more than one in a text.
  function search(words) {
    return endpoints.map(function (endpoint) {
      var points = words.map(function (word) {
        if (has(endpoint.path + ' ' + endpoint.title, word)) { return 100; }
        if (endpoint.parts.some(function (part) { return has(part[1], word); })) { return 10; }
        return has(endpoint.text, word) || endpoint.parts.some(function (part) { return has(part[2], word); }) ? 1 : 0;
      });
      var parts = words.length ? endpoint.parts.filter(function (part) {
        return words.some(function (word) { return has(part[1], word) || has(part[2], word); });
      }) : [];
      parts.sort(function (a, b) { return named(b, words) - named(a, words); });
      return { endpoint: endpoint, parts: parts, points: points.indexOf(0) >= 0 ? 0 : points.reduce(function (a, b) { return a + b; }, 1) };
    }).filter(function (hit) { return hit.points; }).sort(function (a, b) { return b.points - a.points; });
  }

  function named(part, words) { return words.some(function (word) { return has(part[1], word); }) ? 1 : 0; }

  function element(name, text, className) {
    var made = document.createElement(name);
    if (text) { made.textContent = text; }
    if (className) { made.className = className; }
    return made;
  }

  function show() {
    var words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    var hits = search(words);
    found.textContent = '';
    var count = element('p', !hits.length ? 'Nothing found.' : words.length ? hits.length + (hits.length === 1 ? ' endpoint' : ' endpoints') : 'All endpoints');
    count.setAttribute('role', 'status');
    found.appendChild(count);
    var list = found.appendChild(element('ul'));
    hits.forEach(function (hit) {
      var link = list.appendChild(element('li')).appendChild(element('a'));
      link.href = hit.endpoint.link;
      link.appendChild(element('span', hit.endpoint.method.toUpperCase(), 'method ' + hit.endpoint.method));
      link.appendChild(element('code', hit.endpoint.path));
      link.appendChild(element('div', hit.endpoint.title));
      hit.parts.slice(0, 3).forEach(function (part) {
        var line = link.appendChild(element('small', part[0] + ' '));
        line.appendChild(element('b', part[1]));
        if (part[2]) { line.appendChild(document.createTextNode(': ' + (part[2].length > 110 ? part[2].slice(0, 110) + '…' : part[2]))); }
      });
      if (hit.parts.length > 3) { link.appendChild(element('small', 'and ' + (hit.parts.length - 3) + ' more')); }
    });
    found.hidden = false;
  }

  function open() {
    if (endpoints) { return show(); }
    fetch(location.pathname + '?format=openapi').then(function (answer) { return answer.json(); }).then(function (spec) {
      endpoints = read(spec);
      if (document.activeElement === input) { show(); }
    });
  }

  function close() { found.hidden = true; }

  input.addEventListener('focus', open);
  input.addEventListener('input', open);
  input.form.addEventListener('submit', function (event) {      // Enter: the first one
    event.preventDefault();
    var first = found.querySelector('a');
    if (first && !found.hidden) { first.click(); }
  });
  found.addEventListener('click', function (event) {
    if (event.target.closest('a')) { close(); input.blur(); }
  });
  document.addEventListener('click', function (event) {
    if (!input.form.contains(event.target)) { close(); }
  });
  input.form.addEventListener('focusout', function (event) {
    if (event.relatedTarget && !input.form.contains(event.relatedTarget)) { close(); }
  });
  input.form.addEventListener('keydown', function (event) {
    var links = Array.prototype.slice.call(found.querySelectorAll('a'));
    var at = links.indexOf(document.activeElement);
    if (event.key === 'Escape') {
      input.focus();
      close();
    } else if (event.key === 'ArrowDown' && links.length && !found.hidden) {
      event.preventDefault();
      links[Math.min(at + 1, links.length - 1)].focus();
    } else if (event.key === 'ArrowUp' && at >= 0) {
      event.preventDefault();
      (at ? links[at - 1] : input).focus();
    }
  });
}());
