// The chart of the page of one compound: how many genes and TFs its targeting profile holds, and how
// many of them the visitor's own query holds.  The data comes from grandapp/views.py through the script
// tag #compoundchart.
$(document).ready(function () {

  var MINE = '#0f6efd';             // the names of the query, as the arrows that mark them
  var REST = '#cfe2ff';

  var tag = document.getElementById('compoundchart');
  var canvas = document.getElementById('profilesizes');
  if (!tag || !canvas) { return; }
  var chart;
  try { chart = JSON.parse(tag.textContent); } catch (e) { return; }
  if (!chart || !chart.labels.length) { return; }

  var sets = [{label: chart.mine ? 'The rest of the profile' : 'In this profile', data: chart.rest, backgroundColor: chart.mine ? REST : MINE, borderWidth: 0}];
  if (chart.mine) {
    // the query first, so that it starts at the axis and the four bars can be compared by their dark part
    sets.unshift({label: 'From your query', data: chart.mine, backgroundColor: MINE, borderWidth: 0});
  }

  new Chart(canvas.getContext('2d'), {
    type: 'horizontalBar',
    data: {labels: chart.labels, datasets: sets},
    options: {
      responsive: true, maintainAspectRatio: false,
      legend: {display: Boolean(chart.mine), position: 'bottom'},
      title: {display: false},
      scales: {
        xAxes: [{stacked: true, scaleLabel: {display: true, labelString: 'names'},
                 ticks: {beginAtZero: true, precision: 0}}],
        yAxes: [{stacked: true, ticks: {autoSkip: false, fontSize: 11}}]
      },
      tooltips: {
        callbacks: {
          label: function (item, data) {
            return data.datasets[item.datasetIndex].label + ': ' + item.xLabel;
          }
        }
      }
    }
  });
});
