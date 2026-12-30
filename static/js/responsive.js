/* What the pages need on a narrow screen and a style sheet cannot do (the styles are at the end of css/site.css). */
(function () {
  // A table that is wider than the page scrolls in a box of its own, and the page stays in place. Many pages make
  // that box themselves once their table is ready; the other tables get one here. A table that waits for its rows
  // from the server gets it before they come.
  function scrollInBox(settings) {
    var box = $(settings.nTable).parent();
    if (box.css('overflow-x') === 'visible') { box = $(settings.nTable).wrap('<div></div>').parent(); }
    box.addClass('table-scroll').parents('.table-scroll').removeClass('table-scroll');      // the innermost box scrolls
  }
  $(document).on('preInit.dt', function (event, settings) { if (settings.ajax) { scrollInBox(settings); } });
  $(document).on('init.dt', function (event, settings) { setTimeout(scrollInBox, 0, settings); });      // after the page's own code

  // Charts keep the proportions they have on a wide page. On a phone that leaves them too low to read, with the
  // title and the labels squeezed: there they are higher, the title takes several lines, and long labels are cut.
  var phone = window.matchMedia('(max-width: 767.98px)');
  var MAX_RATIO = 1.25, TITLE_LENGTH = 42, LABEL_LENGTH = 14;

  function lines(text) {
    return text.split(/\s+/).reduce(function (all, word) {
      var last = all[all.length - 1];
      if (last && (last + ' ' + word).length <= TITLE_LENGTH) { all[all.length - 1] = last + ' ' + word; } else { all.push(word); }
      return all;
    }, []);
  }

  function shortened(format) {
    return function () {
      var text = format.apply(this, arguments);
      return typeof text === 'string' && text.length > LABEL_LENGTH ? text.slice(0, LABEL_LENGTH - 1) + '\u2026' : text;
    };
  }

  Chart.plugins.register({
    beforeInit: function (chart) {
      var ratio = chart.aspectRatio, options = chart.options, axes = (options.scales || {}).xAxes || [];
      if (axes.length) {
        // Read again at every change of size, so that turning the phone or widening the window is enough
        Object.defineProperty(chart, 'aspectRatio', {
          get: function () { return phone.matches && ratio > MAX_RATIO ? MAX_RATIO : ratio; },
          set: function (value) { ratio = value; }
        });
      }
      if (!phone.matches) { return; }
      if (options.title && typeof options.title.text === 'string') { options.title.text = lines(options.title.text); }
      axes.forEach(function (axis) {
        if (axis.type === 'category') { axis.ticks.callback = shortened(axis.ticks.callback); }
      });
    }
  });
})();
