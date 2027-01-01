/* A table has one entry for each network, motif or PPI. The version of an entry with earlier versions is a button that opens
   them below its row. On the page of priors they are hidden rows; in the tables of networks they are in the <template> of
   the cell, because DataTables would take such rows for entries. */
(function () {
  function earlier(row) { return row.nextUntil(':not(.earlier)'); }

  $(document).on('click', 'button.versions', function () {
    var button = $(this), row = button.closest('tr'), open = button.attr('aria-expanded') !== 'true';
    var popover = bootstrap.Popover.getInstance(this);
    if (popover) { popover.hide(); }
    if (!earlier(row).length) {
      row.closest('table').DataTable().row(row).child(button.siblings('template').html(), 'earlier').show();
    }
    earlier(row).prop('hidden', !open);
    button.attr('aria-expanded', open);
  });

  // A link to an earlier version, as /priors/#regMatCont2ProcessedEdges, opens it.
  function follow() {
    var row = $('tr.earlier[hidden]').filter(function () { return '#' + this.id === location.hash; });
    row.prevAll(':not(.earlier)').first().find('button.versions').trigger('click');
    row.each(function () { this.scrollIntoView({block: 'center', behavior: 'instant'}); });
  }
  $(follow);
  $(window).on('hashchange', follow);
})();
