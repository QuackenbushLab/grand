// The volcano plots of a targeting tab: how far each gene and each TF is targeted differently here
// than in the other networks of the same kind, and how strong the evidence is.  The data comes from
// grandapp/targeting.py through window.genevolcano and window.tfvolcano.
$(document).ready(function () {

  var PASSING = '#28a744';          // genes, as in the bar chart above
  var PASSINGTF = '#0f6efd';        // regulators, likewise
  var REST = 'rgba(108, 117, 125, 0.35)';
  var CUT = 0.05;                   // the corrected P-value a point has to beat to be coloured
  var CUTY = -Math.log10(CUT) - 0.0005;      // where that sits on the y axis, as the server rounds it

  function points(data, colour) {
    var passing = [], rest = [];
    for (var i = 0; i < data.x.length; i++) {
      (data.y[i] >= CUTY ? passing : rest).push({x: data.x[i], y: data.y[i], name: data.name[i]});
    }
    return [
      {label: 'FDR < 0.05', data: passing, backgroundColor: colour, pointRadius: 2, pointHoverRadius: 5},
      {label: 'the rest', data: rest, backgroundColor: REST, pointRadius: 1.5, pointHoverRadius: 5}
    ];
  }

  function line(data) {
    // where the corrected P-value reaches 0.05
    var edge = Math.max(Math.abs(Math.min.apply(null, data.x)), Math.abs(Math.max.apply(null, data.x))) * 1.05;
    return {
      type: 'line', label: 'FDR = 0.05', fill: false, borderColor: 'rgba(33, 37, 41, 0.45)', borderWidth: 1,
      borderDash: [6, 4], pointRadius: 0, pointHoverRadius: 0,
      data: [{x: -edge, y: -Math.log10(CUT)}, {x: edge, y: -Math.log10(CUT)}]
    };
  }

  function draw(where, data, colour, what) {
    var canvas = document.getElementById(where);
    if (!canvas || !data || !data.x || !data.x.length) { return; }
    new Chart(canvas.getContext('2d'), {
      type: 'scatter',
      data: {datasets: points(data, colour).concat([line(data)])},
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: {duration: 0},
        hover: {mode: 'nearest', intersect: true},
        legend: {display: true, position: 'bottom', labels: {usePointStyle: true, filter: function (item) {
          return item.text !== 'the rest' || true; }}},
        title: {display: true, text: what + ' targeted differently ' + data.about},
        tooltips: {
          mode: 'nearest', intersect: true,
          callbacks: {
            title: function () { return ''; },
            label: function (item, held) {
              var point = held.datasets[item.datasetIndex].data[item.index];
              if (point.name === undefined) { return 'FDR = 0.05'; }
              var fdr = Math.pow(10, -point.y);
              return point.name + ': ' + (point.x > 0 ? '+' : '') + point.x.toFixed(2) + ', FDR ' +
                     (fdr < 0.001 ? fdr.toExponential(1) : fdr.toFixed(3));
            }
          }
        },
        scales: {
          xAxes: [{
            type: 'linear', position: 'bottom',
            scaleLabel: {display: true, labelString: 'Difference in standardized targeting'},
            gridLines: {color: 'rgba(0, 0, 0, 0.05)'}
          }],
          yAxes: [{
            scaleLabel: {display: true, labelString: '-log10(FDR)'},
            ticks: {beginAtZero: true},
            gridLines: {color: 'rgba(0, 0, 0, 0.05)'}
          }]
        }
      }
    });
  }

  draw('genevolcano', window.genevolcano, PASSING, 'Genes');
  draw('tfvolcano', window.tfvolcano, PASSINGTF, (window.regulator || 'TF') + 's');
});
