// The charts of the page of one gene and of one regulator: where it is targeted most over a set of
// networks, and where its gene is expressed most.  The data comes from grandapp/profiles.py through
// the script tag #profilecharts, and each bar leads to the page of its network.
$(document).ready(function () {

  var TARGETING = '#0f6efd';        // as the bars of a targeting tab
  var EXPRESSION = '#28a744';

  function held() {
    var tag = document.getElementById('profilecharts');
    if (!tag) { return []; }
    try { return JSON.parse(tag.textContent) || []; } catch (e) { return []; }
  }

  function draw(chart) {
    var canvas = document.getElementById(chart.canvas);
    if (!canvas || !chart.values.length) { return; }
    var colour = chart.kind === 'expression' ? EXPRESSION : TARGETING;
    new Chart(canvas.getContext('2d'), {
      type: 'horizontalBar',
      data: {
        labels: chart.labels,
        datasets: [{label: chart.title, data: chart.values, backgroundColor: colour, borderWidth: 0}]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        legend: {display: false},
        title: {display: false},
        scales: {
          xAxes: [{
            scaleLabel: {display: true, labelString: chart.kind === 'expression' ? 'median expression' : 'standardized targeting'},
            ticks: {beginAtZero: true}       // a bar is read by its length, so it starts at zero
          }],
          yAxes: [{ticks: {autoSkip: false, fontSize: 10}}]
        },
        tooltips: {
          callbacks: {
            label: function (item) {
              return (chart.kind === 'expression' ? 'median expression: ' : 'targeting: ') + item.xLabel;
            }
          }
        },
        onClick: function (event, points) {
          var at = points && points.length ? points[0]._index : -1;
          if (at >= 0 && chart.pages && chart.pages[at]) { window.location = chart.pages[at]; }
        }
      }
    });
  }

  held().forEach(draw);
});
