// Chart of the help page: the networks GRAND holds, publication by publication.
// Its data (static/js/publicationNetworks.csv: date, publication, networks, data, url) is written
// from the site's database by src/builddbDf/publicationChart.py.

var TITLE = 'Contribution of individual publications to GRAND networks';

// Caption underneath the chart
var CAPTION = 'Each step is a publication: point at it to see the networks it added, click it to open ' +
  'the publication. Zoom in to see more annotations.';

// x-axis label
var X_AXIS = 'Year';

// y-axis label
var Y_AXIS = 'Number of networks';

// `true` to show the legend, `false` to hide
var SHOW_LEGEND = false;


$(document).ready(function() {

  // Read data file and create a chart
  $.get(dataurl, function(csvString) {

    var rows = Papa.parse(csvString, { header: true, skipEmptyLines: true }).data;

    // One point per publication, at the total its networks bring GRAND to
    var total = 0;
    var publications = rows.map(function(row) {
      var added = parseInt(row.networks, 10);
      total += added;
      return {
        x: Date.parse(row.date),
        y: total,
        added: added,
        publication: row.publication,
        what: row.data,
        url: row.url
      };
    });

    // The line starts from no network at the beginning of the first year and runs to today
    var firstYear = new Date(publications[0].x).getUTCFullYear();
    var line = [{ x: Date.UTC(firstYear, 0, 1), y: 0, marker: { enabled: false } }]
      .concat(publications)
      .concat([{ x: Math.max(Date.now(), publications[publications.length - 1].x), y: total,
                 marker: { enabled: false } }]);

    var annotationPoints = publications.map(function(point) {
      return {
        point: { xAxis: 0, yAxis: 0, x: point.x, y: point.y },
        text: point.publication,
        // where labels overlap, the publication with the most networks keeps its label
        labelrank: point.added
      };
    });

    // Now create the chart
    Highcharts.chart('highcontainer', {

      chart: {
        type: 'line',
        zooming: {
          type: 'x'
        },
        panning: true,
        panKey: 'shift',
        scrollablePlotArea: {
            minWidth: 600
        }
      },

      title: { text: TITLE },
      caption: { text: CAPTION },
      credits: { enabled: false },

      annotations: [{
        labelOptions: {
          backgroundColor: 'rgba(255,255,255,0.8)',
          verticalAlign: 'bottom',
          y: -10
        },
        labels: annotationPoints,
        visible: true,
      }],

      xAxis: {
        type: 'datetime',
        title: { text: X_AXIS },
      },

      yAxis: {
        min: 0,
        // room for the label of the last publication
        maxPadding: 0.2,
        endOnTick: false,
        title: { text: Y_AXIS },
        labels: { formatter: function() { return this.value.toLocaleString('en-US'); } }
      },

      legend: { enabled: SHOW_LEGEND },

      tooltip: {
        formatter: function() {
          var point = this.point.options;
          var sum = '<b>' + this.y.toLocaleString('en-US') + '</b> networks in GRAND';
          if (!point.publication) { return sum; }
          return '<b>' + point.publication + '</b>, ' + Highcharts.dateFormat('%B %Y', this.x) +
            '<br>+' + point.added.toLocaleString('en-US') + ' networks. ' + point.what +
            '<br>' + sum;
        }
      },

      series: [{
        name: Y_AXIS,
        data: line,
        step: 'left',
        marker: { enabled: true, radius: 3 }
      }],

      plotOptions: {
        series: {
            cursor: 'pointer',
            point: {
                events: {
                    click: function() {
                      if (this.options.url) { window.open(this.options.url, '_blank', 'noopener'); }
                    }
                }
            }
        }
        },

    });

  });

});
