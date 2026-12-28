/*
 * The "Configuration panel" of the network drawings (vis-network 10).
 *
 * The panel is the library's own list of options, and it only edits options that hold for
 * the whole drawing. Our drawings give every node a type (TF, gene, ...) and every edge its
 * own colour and arrow, and in vis-network a node's type and an item's own settings win over
 * the options of the whole drawing. Many controls therefore changed nothing, and the colour
 * controls stopped with an error. This file
 *   1. restores a canvas helper that the library's colour picker still calls,
 *   2. turns what every edge asks for (its arrow) into an option of the whole drawing,
 *   3. adds a colour and a shape per type of node and a colour per kind of edge,
 *   4. leaves out of the panel the options that cannot act on the drawing at hand,
 *   5. keeps the panel from failing on its last slider, and
 *   6. shows the colour wheel in full: the library drew a quarter of it on high-density
 *      screens, and none of it for an option that has no colour yet.
 *
 * Use, in a drawing script:
 *   var panel = grandNetworkOptions.prepare(data, options);   // before new vis.Network(...)
 *   network = new vis.Network(container, data, options);
 *   panel.attach(network);
 */
(function () {
  "use strict";

  // 1. vis-network 10's colour picker calls ctx.circle(), which vis-network 9 added to the
  //    canvas and version 10 no longer does: opening any colour control of the panel
  //    stopped with "circle is not a function".
  if (typeof CanvasRenderingContext2D !== "undefined" && !CanvasRenderingContext2D.prototype.circle) {
    CanvasRenderingContext2D.prototype.circle = function (x, y, r) {
      this.beginPath();
      this.arc(x, y, r, 0, 2 * Math.PI, false);
      this.closePath();
    };
  }

  // The shapes the library's own panel offers.
  var SHAPES = ["ellipse", "box", "circle", "database", "diamond", "dot", "square", "star",
                "text", "triangle", "triangleDown", "hexagon"];
  // The server colours an edge by the sign of its weight.
  var EDGE_KINDS = ["green", "red"];
  var EDGE_NAMES = { green: "Positive edges", red: "Negative edges" };

  // A colour as "#rrggbb", which is what <input type="color"> takes.
  function toHex(colour) {
    var ctx = document.createElement("canvas").getContext("2d");
    ctx.fillStyle = colour;
    return /^#[0-9a-f]{6}$/i.test(ctx.fillStyle) ? ctx.fillStyle : "#848484";
  }

  // An edge's own colour, written so that the opacity set for all edges still applies to it.
  function edgeColour(colour) {
    return { color: colour, highlight: colour, hover: colour };
  }

  function has(item, key) {
    return item[key] !== undefined && item[key] !== null;
  }

  function element(tag, className, text) {
    var el = document.createElement(tag);
    el.className = className;
    if (text !== undefined) { el.textContent = text; }
    return el;
  }

  function prepare(data, options) {
    var nodes = data.nodes;
    // The page keeps its own list of edges (for the table and for downloads): work on copies.
    var edges = data.edges.map(function (edge, i) {
      var copy = Object.assign({}, edge);
      if (!has(copy, "id")) { copy.id = "edge" + i; }
      // The server marks the edges of the prior with a number, and on some pages the other
      // edges with 0. The library dashes every edge whose "dashes" is not exactly false.
      if (typeof copy.dashes === "number") { copy.dashes = copy.dashes !== 0; }
      return copy;
    });
    options.edges = options.edges || {};
    options.groups = options.groups || {};
    options.configure = options.configure || {};

    // 2. An arrow that every edge asks for becomes the arrow of the whole drawing, which the
    //    panel's arrow boxes switch on and off.
    var arrows = edges.length ? edges[0].arrows : undefined;
    if (typeof arrows === "string" && edges.every(function (edge) { return edge.arrows === arrows; })) {
      options.edges.arrows = {};
      ["to", "middle", "from"].forEach(function (end) {
        if (arrows.indexOf(end) !== -1) { options.edges.arrows[end] = { enabled: true }; }
      });
      edges.forEach(function (edge) { delete edge.arrows; });
    }

    // 3a. The kinds of edge: one per colour the server used.
    var edgeKinds = [];
    var kindOf = {};
    edges.forEach(function (edge) {
      if (typeof edge.color !== "string") { return; }
      var kind = kindOf[edge.color];
      if (!kind) {
        kind = kindOf[edge.color] = {
          name: edge.color,
          label: EDGE_NAMES[edge.color] || edge.color + " edges",
          colour: toHex(edge.color),
          ids: [],
        };
        edgeKinds.push(kind);
      }
      kind.ids.push(edge.id);
      edge.color = edgeColour(kind.colour);
    });
    edgeKinds.sort(function (a, b) {
      return (EDGE_KINDS.indexOf(a.name) + 1 || 99) - (EDGE_KINDS.indexOf(b.name) + 1 || 99);
    });

    // 3b. The types of node: the groups the drawing styles. A type takes its name from its
    //     marker in the legend (a fixed node that the simulation leaves alone).
    var nodeKinds = [];
    var typeOf = {};
    nodes.forEach(function (node) {
      var style = options.groups[node.group];
      if (!style) { return; }
      var kind = typeOf[node.group];
      if (!kind) {
        kind = typeOf[node.group] = { name: node.group, label: node.group + " nodes", colour: toHex(style.color) };
        nodeKinds.push(kind);
      }
      if (node.fixed === true && node.physics === false && node.label) {
        kind.label = node.label + " nodes";
      }
    });

    // 4. Options that cannot act on this drawing stay out of the panel.
    var hidden = [
      "nodes.color", "nodes.shape",              // set per type of node, above the panel
      "nodes.shapeProperties.interpolation",     // these two are for nodes drawn as images
      "nodes.shapeProperties.useImageSize",
      "edges.font", "edges.labelHighlightBold",  // edges carry no label
      "edges.scaling.label",
      "nodes.scaling.label",                     // the library does not pass this one on to drawn nodes
    ];
    // A size follows either the value of each node or edge, or one setting for all of them.
    hidden.push(nodes.some(function (node) { return has(node, "value"); }) ? "nodes.size" : "nodes.scaling");
    hidden.push(edges.some(function (edge) { return has(edge, "value"); }) ? "edges.width" : "edges.scaling");
    if (edgeKinds.length) {                      // set per kind of edge, above the panel
      hidden.push("edges.color.color", "edges.color.highlight", "edges.color.hover", "edges.color.inherit");
    }
    if (edges.some(function (edge) { return has(edge, "dashes"); })) {
      hidden.push("edges.dashes");               // dashes mark the edges of the prior
    }
    if (!edges.some(function (edge) { return edge.from === edge.to; })) {
      hidden.push("edges.selfReferenceSize", "edges.selfReference");
    }
    // The library's panel stops with an error, and can vanish, when its very last control is a
    // slider moved near an end of its range: for the hint it then shows, it looks up the
    // element after that control. With its "generate options" button switched on, the panel
    // ends with that button instead; main.css keeps the button out of sight.
    options.configure.showButton = true;
    options.configure.filter = function (option, path) {
      var name = path.concat(option).join(".");
      return !hidden.some(function (entry) {
        return name === entry || name.indexOf(entry + ".") === 0;
      });
    };

    data.nodes = new vis.DataSet(nodes);
    data.edges = new vis.DataSet(edges);

    // When a type of node is restyled the library clears the "fixed" of every node and does
    // not put it back (it looks a node's data up by a text id, and ours are numbers). So
    // each node is handed its own: what its data say (the markers of the legend are fixed in
    // place), else the panel's setting for all nodes.
    var fixed = { x: false, y: false };
    function restoreFixed() {
      data.nodes.update(nodes.map(function (node) {
        return { id: node.id, fixed: has(node, "fixed") ? node.fixed : { x: fixed.x, y: fixed.y } };
      }));
    }

    function attach(network) {
      var container = options.configure.container;

      // 6. The library keeps the colour wheel as a picture and puts it back each time the
      //    picker opens, but takes that picture at the wheel's size in CSS pixels. On a
      //    high-density screen the canvas holds more pixels than that, and only the top left
      //    quarter of the wheel came back. Take the picture at the size of the canvas. And
      //    for an option without a colour yet (the background of the labels) the library does
      //    not put the picture back at all: do it whenever the picker opens.
      var picker = network.configurator && network.configurator.colorPicker;
      if (picker && typeof picker._generateHueCircle === "function") {
        var generate = picker._generateHueCircle;
        picker._generateHueCircle = function () {
          var canvas = this.colorPickerCanvas;
          if (this.hueCircle && this.hueCircle.width !== canvas.width) {
            this.generated = false;               // the window moved to a screen of another density
          }
          var fresh = this.generated === false;
          generate.call(this);
          if (fresh) {
            this.hueCircle = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
          }
          this._updatePicker();
        };
      }

      // 3. One line per type of node (colour and shape) and per kind of edge (colour),
      //    in the look of the library's panel and placed right above it.
      if (container && nodeKinds.length + edgeKinds.length) {
        var block = element("div", "vis-configuration-wrapper grand-network-types");
        var head = element("div", "vis-configuration vis-config-item vis-config-s0");
        head.appendChild(element("div", "vis-configuration vis-config-header", "types"));
        block.appendChild(head);

        var waiting = null;                       // at most one redraw per frame while a colour is dragged
        var soon = function (apply) {
          if (waiting === null) {
            window.requestAnimationFrame(function () { var run = waiting; waiting = null; run(); });
          }
          waiting = apply;
        };
        var line = function (kind, onColour) {
          var row = element("div", "vis-configuration vis-config-item vis-config-s2");
          row.appendChild(element("div", "vis-configuration vis-config-label vis-config-s2", kind.label + ":"));
          var colour = element("input", "vis-configuration");
          colour.type = "color";
          colour.value = kind.colour;
          colour.title = "Colour of the " + kind.label.toLowerCase();
          colour.setAttribute("aria-label", colour.title);
          colour.addEventListener("input", function () {
            kind.colour = colour.value;
            soon(onColour);
          });
          row.appendChild(colour);
          block.appendChild(row);
          return row;
        };
        var setNodeTypes = function () {
          var groups = {};
          Object.keys(options.groups).forEach(function (name) {
            groups[name] = Object.assign({}, options.groups[name]);
          });
          network.setOptions({ groups: groups });
          restoreFixed();
        };

        nodeKinds.forEach(function (kind) {
          var row = line(kind, function () {
            options.groups[kind.name].color = kind.colour;
            setNodeTypes();
          });
          var shape = element("select", "vis-configuration vis-config-select");
          shape.title = "Shape of the " + kind.label.toLowerCase();
          shape.setAttribute("aria-label", shape.title);
          SHAPES.forEach(function (name) {
            var option = element("option", "", name);
            option.value = name;
            shape.appendChild(option);
          });
          shape.value = options.groups[kind.name].shape || options.nodes.shape;
          shape.addEventListener("change", function () {
            options.groups[kind.name].shape = shape.value;
            setNodeTypes();
          });
          row.appendChild(shape);
        });
        edgeKinds.forEach(function (kind) {
          line(kind, function () {
            data.edges.update(kind.ids.map(function (id) {
              return { id: id, color: edgeColour(kind.colour) };
            }));
          });
        });
        container.parentNode.insertBefore(block, container);
      }

      network.on("configChange", function (changed) {
        if (changed.nodes && changed.nodes.fixed) {
          Object.assign(fixed, changed.nodes.fixed);
          restoreFixed();
        }
        // The library works out the sizes that follow a node's or an edge's value when the
        // data change, not when the range of sizes does: hand it the data again.
        var ofNodes = changed.nodes && changed.nodes.scaling;
        var ofEdges = changed.edges && changed.edges.scaling;
        if (ofNodes || ofEdges) {
          window.setTimeout(function () {         // once the panel has set the option itself
            [ofNodes && data.nodes, ofEdges && data.edges].forEach(function (items) {
              if (items) {
                items.update(items.getIds().map(function (id) { return { id: id }; }));
              }
            });
          }, 0);
        }
      });
    }

    return { attach: attach };
  }

  window.grandNetworkOptions = { prepare: prepare };
})();
