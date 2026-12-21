from __future__ import annotations

import networkx as nx
import pydot

from mesh_graph.observability import traced_span

_SUPPORTED = {"png", "svg", "dot"}


def _to_pydot(G: nx.Graph, *, layout_prog: str) -> pydot.Dot:
    pd = nx.nx_pydot.to_pydot(G)
    for key in ("label", "labelloc"):
        value = G.graph.get(key)
        if isinstance(value, str):
            pd.set(key, value)
    if layout_prog == "sfdp":
        pd.set("overlap", "prism")
        pd.set("sep", "+8")
        pd.set("esep", "+2")
        pd.set("outputorder", "edgesfirst")
        pd.set("K", "1.6")
        pd.set("repulsiveforce", "2")

    rank_source = G.graph.get("rank_source_node")
    if isinstance(rank_source, str) and G.has_node(rank_source):
        sub = pydot.Subgraph(graph_name="rank_source")
        sub.set("rank", "source")
        sub.add_node(pydot.Node(rank_source))
        pd.add_subgraph(sub)

    rank_sink = G.graph.get("rank_sink_node")
    if isinstance(rank_sink, str) and G.has_node(rank_sink):
        sub = pydot.Subgraph(graph_name="rank_sink")
        sub.set("rank", "sink")
        sub.add_node(pydot.Node(rank_sink))
        pd.add_subgraph(sub)

    community_nodes: dict[int, list[str]] = {}
    for pydot_node in pd.get_nodes():
        name = pydot_node.get_name()
        cid = G.nodes[name].get("community_id") if G.has_node(name) else None
        if cid is not None:
            community_nodes.setdefault(cid, []).append(name)

    if community_nodes:
        pd.set("compound", "true")
        _COMMUNITY_COLORS = [
            "#ff6b6b",
            "#4ecdc4",
            "#45b7d1",
            "#96ceb4",
            "#ffeaa7",
            "#dfe6e9",
            "#ff9ff3",
            "#54a0ff",
        ]
        community_labels = G.graph.get("community_labels", {})
        for cid, members in community_nodes.items():
            sub = pydot.Subgraph(graph_name=f"cluster_{cid}")
            sub.set("label", community_labels.get(cid, f"Community {cid}"))
            sub.set("style", "rounded")
            sub.set("color", _COMMUNITY_COLORS[cid % len(_COMMUNITY_COLORS)])
            for name in members:
                sub.add_node(pydot.Node(name))
            pd.add_subgraph(sub)

    return pd


_SVG_INJECTION = b"""
  <script>
    <![CDATA[
      if (window === window.top) {
        window.addEventListener('load', function() {
          var svgEl = document.documentElement;
          svgEl.style.width = '100vw';
          svgEl.style.height = '100vh';
          svgEl.style.margin = '0';
          svgEl.style.overflow = 'hidden';
          svgEl.style.touchAction = 'none';
          if (document.body) document.body.style.margin = '0';

          function createTouchEventsHandler() {
            var MIN_PINCH_DIST = 20;
            var listeners = null;
            return {
              haltEventListeners: ['touchstart', 'touchend', 'touchmove', 'touchleave', 'touchcancel'],
              init: function(options) {
                var el = options.svgElement;
                var instance = options.instance;
                var isPanning = false;
                var lastPanX = 0;
                var lastPanY = 0;
                var lastPinchDistance = 0;
                var lastPinchCenter = null;

                function getDist(t0, t1) {
                  return Math.hypot(t0.clientX - t1.clientX, t0.clientY - t1.clientY);
                }

                function getCenter(t0, t1) {
                  var rect = el.getBoundingClientRect();
                  return {
                    x: (t0.clientX + t1.clientX) / 2 - rect.left,
                    y: (t0.clientY + t1.clientY) / 2 - rect.top
                  };
                }

                function onTouchStart(e) {
                  if (e.touches.length === 1) {
                    isPanning = true;
                    lastPanX = e.touches[0].clientX;
                    lastPanY = e.touches[0].clientY;
                    lastPinchDistance = 0;
                    lastPinchCenter = null;
                  } else if (e.touches.length === 2) {
                    e.preventDefault();
                    isPanning = false;
                    var dist = getDist(e.touches[0], e.touches[1]);
                    if (dist >= MIN_PINCH_DIST) {
                      lastPinchDistance = dist;
                      lastPinchCenter = getCenter(e.touches[0], e.touches[1]);
                    } else {
                      lastPinchDistance = 0;
                      lastPinchCenter = null;
                    }
                  } else {
                    e.preventDefault();
                    isPanning = false;
                    lastPinchDistance = 0;
                    lastPinchCenter = null;
                  }
                }

                function onTouchMove(e) {
                  if (e.touches.length === 1) {
                    e.preventDefault();
                    if (!isPanning) {
                      isPanning = true;
                      lastPanX = e.touches[0].clientX;
                      lastPanY = e.touches[0].clientY;
                      return;
                    }
                    var dx = e.touches[0].clientX - lastPanX;
                    var dy = e.touches[0].clientY - lastPanY;
                    lastPanX = e.touches[0].clientX;
                    lastPanY = e.touches[0].clientY;
                    instance.panBy({ x: dx, y: dy });
                  } else if (e.touches.length === 2) {
                    e.preventDefault();
                    var dist = getDist(e.touches[0], e.touches[1]);
                    var center = getCenter(e.touches[0], e.touches[1]);
                    if (dist < MIN_PINCH_DIST) return;
                    if (lastPinchDistance < MIN_PINCH_DIST || !lastPinchCenter) {
                      lastPinchDistance = dist;
                      lastPinchCenter = center;
                      return;
                    }
                    var pdx = center.x - lastPinchCenter.x;
                    var pdy = center.y - lastPinchCenter.y;
                    if (pdx !== 0 || pdy !== 0) {
                      instance.panBy({ x: pdx, y: pdy });
                    }
                    var scaleDelta = Math.max(0.5, Math.min(2.0, dist / lastPinchDistance));
                    instance.zoomAtPointBy(scaleDelta, center);
                    lastPinchDistance = dist;
                    lastPinchCenter = center;
                  }
                }

                function onTouchEndOrCancel(e) {
                  lastPinchDistance = 0;
                  lastPinchCenter = null;
                  if (e.touches.length === 1) {
                    isPanning = true;
                    lastPanX = e.touches[0].clientX;
                    lastPanY = e.touches[0].clientY;
                  } else {
                    isPanning = false;
                  }
                }

                listeners = {
                  el: el,
                  touchstart: onTouchStart,
                  touchmove: onTouchMove,
                  touchend: onTouchEndOrCancel,
                  touchcancel: onTouchEndOrCancel
                };
                el.addEventListener('touchstart', onTouchStart, { passive: false });
                el.addEventListener('touchmove', onTouchMove, { passive: false });
                el.addEventListener('touchend', onTouchEndOrCancel, { passive: false });
                el.addEventListener('touchcancel', onTouchEndOrCancel, { passive: false });
              },
              destroy: function() {
                if (!listeners) return;
                listeners.el.removeEventListener('touchstart', listeners.touchstart);
                listeners.el.removeEventListener('touchmove', listeners.touchmove);
                listeners.el.removeEventListener('touchend', listeners.touchend);
                listeners.el.removeEventListener('touchcancel', listeners.touchcancel);
                listeners = null;
              }
            };
          }

          var scriptUrl = 'https://cdn.jsdelivr.net/npm/svg-pan-zoom@3.6.1/dist/svg-pan-zoom.min.js';
          var script = document.createElementNS('http://www.w3.org/2000/svg', 'script');
          script.setAttribute('href', scriptUrl);
          script.setAttributeNS('http://www.w3.org/1999/xlink', 'xlink:href', scriptUrl);
          script.onload = function() {
            var pz = svgPanZoom(svgEl, {
              zoomEnabled: true,
              mouseWheelZoomEnabled: false,
              controlIconsEnabled: true,
              fit: true,
              center: true,
              contain: true,
              minZoom: 0.01,
              maxZoom: 10,
              customEventsHandler: createTouchEventsHandler()
            });
            window.addEventListener('resize', function() {
              pz.resize();
            });

            // Custom wheel handler: works around svg-pan-zoom's uniwheel detection
            // failing in standalone image/svg+xml documents and hijacks plain scroll,
            // Ctrl+scroll, and trackpad pinch-to-zoom.
            window.addEventListener('wheel', function(e) {
              e.preventDefault();
              var dy = e.deltaY;
              if (e.deltaMode === 1) dy *= 16;
              else if (e.deltaMode === 2) dy *= window.innerHeight;
              if (!dy) return;
              var sensitivity = (e.ctrlKey && Math.abs(dy) < 40) ? 0.01 : 0.002;
              var scaleFactor = Math.max(0.5, Math.min(2.0, Math.exp(-dy * sensitivity)));
              var rect = svgEl.getBoundingClientRect();
              pz.zoomAtPointBy(scaleFactor, {
                x: e.clientX - rect.left,
                y: e.clientY - rect.top
              });
            }, { passive: false });

            // Keyboard zoom shortcuts (plain or Ctrl/Cmd)
            window.addEventListener('keydown', function(e) {
              if (e.key === '+' || e.key === '=') {
                e.preventDefault();
                pz.zoomIn();
              } else if (e.key === '-' || e.key === '_') {
                e.preventDefault();
                pz.zoomOut();
              } else if (e.key === '0') {
                e.preventDefault();
                pz.reset();
              }
            });

            // Prevent accidental navigation when dragging over a clickable node
            var isDragging = false;
            var startX, startY;
            svgEl.addEventListener('mousedown', function(e) {
              isDragging = false;
              startX = e.clientX;
              startY = e.clientY;
            });
            svgEl.addEventListener('mousemove', function(e) {
              if (startX !== undefined && startY !== undefined) {
                if (Math.abs(e.clientX - startX) > 3 || Math.abs(e.clientY - startY) > 3) {
                  isDragging = true;
                }
              }
            });
            svgEl.addEventListener('mouseup', function() {
              startX = undefined;
              startY = undefined;
            });
            svgEl.addEventListener('click', function(e) {
              if (isDragging) {
                e.preventDefault();
                e.stopPropagation();
                isDragging = false;
              }
            }, true);
          };
          svgEl.appendChild(script);
        });
      }
    ]]>
  </script>
</svg>"""


def render(G: nx.Graph, format: str, *, layout_prog: str = "dot") -> bytes:
    fmt = format.lower()
    if fmt not in _SUPPORTED:
        raise ValueError(f"Unsupported format '{format}'. Use one of: {', '.join(_SUPPORTED)}")

    with traced_span(
        "renderer.to_pydot",
        warn_ms=1000,
        attributes={"graph.node_count": len(G.nodes), "graph.edge_count": len(G.edges)},
    ):
        pd = _to_pydot(G, layout_prog=layout_prog)

    if fmt == "dot":
        return pd.to_string().encode()

    with traced_span(
        f"renderer.graphviz.create_{fmt}", warn_ms=5000, attributes={"graphviz.prog": layout_prog}
    ):
        if fmt == "png":
            return pd.create_png(prog=layout_prog)
        svg_bytes = pd.create_svg(prog=layout_prog)
        idx = svg_bytes.rfind(b"</svg>")
        if idx == -1:
            return svg_bytes
        return svg_bytes[:idx] + _SVG_INJECTION + svg_bytes[idx + len(b"</svg>") :]
