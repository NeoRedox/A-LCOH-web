/* Optimization 3D voxel viewer — solid-cube mesh3d rendering.

   Each case is rendered as a small filled cube whose faces are coloured
   by its KPI. Visually matches the matplotlib voxel plot in the PDF
   (instead of floating point markers).

   Reads inline <script id="optimization-mesh-data"> JSON payload:
     - cases: list of {membrane_name, cathode_pressure_bar, n_total_stacks,
                       membrane_thickness_um, lcoh_usd_per_kg, nav_musd,
                       electricity_LCOH_contribution, ...}
     - objective: "min_lcoh" | "max_nav"
     - objective_label: human-readable
     - color_stops: ["#F5F5F5", "#FEA183", "#FD6231", "#3D3D3D"]
     - color_reversed: bool (true for min_lcoh)

   Renders into #optimization-plotly-3d. On failure, falls back to the
   static PNG <img>. All errors caught — never throws to the page. */

(function () {
  function fallbackToPNG(container, scenarioId) {
    if (!container) return;
    if (!scenarioId) {
      container.innerHTML =
        '<div class="alert alert-warning mb-0">' +
        '<i class="bi bi-exclamation-triangle me-1"></i>' +
        'Unable to render the 3D view. Please consult the PDF report ' +
        'for the static figure.</div>';
      return;
    }
    var img = document.createElement('img');
    img.src = '/scenarios/' + scenarioId + '/optimization-charts/voxel_3d.png';
    img.alt = '3D optimization heatmap (static fallback)';
    img.className = 'img-fluid';
    img.onerror = function () {
      container.innerHTML =
        '<div class="alert alert-warning mb-0">' +
        '<i class="bi bi-exclamation-triangle me-1"></i>' +
        'Unable to render the 3D view. Please consult the PDF report ' +
        'for the static figure.</div>';
    };
    container.innerHTML = '';
    container.appendChild(img);
  }

  function scenarioIdFromURL() {
    var m = window.location.pathname.match(/\/scenarios\/([0-9a-f-]+)\//i);
    return m ? m[1] : null;
  }

  /* Smallest non-zero gap between consecutive unique values of an axis.
     Used to size cubes proportionally to the mesh grid spacing.
     Cyclomatic complexity: 3   Algorithmic complexity: O(N log N) */
  function minGap(values) {
    var unique = Array.from(new Set(values.filter(function (v) {
      return v != null && !isNaN(v);
    }))).sort(function (a, b) { return a - b; });
    if (unique.length < 2) return 1;
    var minDiff = Infinity;
    for (var i = 1; i < unique.length; i++) {
      var d = unique[i] - unique[i - 1];
      if (d > 0 && d < minDiff) minDiff = d;
    }
    return minDiff === Infinity ? 1 : minDiff;
  }

  /* Build one combined mesh3d trace where each case is a small cube
     (8 vertices, 12 triangles) coloured by its KPI value. Returns the
     trace object ready to pass to Plotly.newPlot.
     Cyclomatic complexity: 5   Algorithmic complexity: O(N) where N = cases */
  function buildVoxelTrace(cases, kpiCol, kpiLabel, colorscale, vmin, vmax) {
    var xs = cases.map(function (c) { return c.n_total_stacks; });
    var ys = cases.map(function (c) { return c.cathode_pressure_bar; });
    var zs = cases.map(function (c) { return c.membrane_thickness_um; });
    var dx = minGap(xs) * 0.85;
    var dy = minGap(ys) * 0.85;
    var dz = minGap(zs) * 0.85;

    var X = [], Y = [], Z = [];
    var I = [], J = [], K = [];
    var intensity = [];
    var hovertext = [];

    /* 8 cube corners encoded as offset signs in (x, y, z). Order matters
       for the triangle indices below — keep aligned. */
    var corners = [
      [-1, -1, -1], [-1, -1, 1], [-1, 1, -1], [-1, 1, 1],
      [ 1, -1, -1], [ 1, -1, 1], [ 1, 1, -1], [ 1, 1, 1]
    ];
    /* 12 triangles, 2 per face (outward-winding) */
    var tris = [
      [0, 2, 3], [0, 3, 1],   // -x
      [4, 5, 7], [4, 7, 6],   // +x
      [0, 1, 5], [0, 5, 4],   // -y
      [2, 6, 7], [2, 7, 3],   // +y
      [0, 4, 6], [0, 6, 2],   // -z
      [1, 3, 7], [1, 7, 5]    // +z
    ];

    for (var c = 0; c < cases.length; c++) {
      var cc = cases[c];
      var x0 = cc.n_total_stacks;
      var y0 = cc.cathode_pressure_bar;
      var z0 = cc.membrane_thickness_um;
      var val = cc[kpiCol];
      if (val == null || x0 == null || y0 == null || z0 == null) continue;

      var base = X.length;
      var info = cc.membrane_name + '<br>' +
        (y0 || 0).toFixed(1) + ' bar, ' + x0 + ' stacks<br>' +
        'LCOH: ' + (cc.lcoh_usd_per_kg != null ? cc.lcoh_usd_per_kg.toFixed(2) : '—') + ' $/kg<br>' +
        'NAV: ' + (cc.nav_musd != null ? cc.nav_musd.toFixed(2) : '—') + ' M$';

      for (var v = 0; v < 8; v++) {
        var corner = corners[v];
        X.push(x0 + corner[0] * dx / 2);
        Y.push(y0 + corner[1] * dy / 2);
        Z.push(z0 + corner[2] * dz / 2);
        intensity.push(val);
        hovertext.push(info);
      }
      for (var t = 0; t < tris.length; t++) {
        I.push(base + tris[t][0]);
        J.push(base + tris[t][1]);
        K.push(base + tris[t][2]);
      }
    }

    return {
      type: 'mesh3d',
      x: X, y: Y, z: Z,
      i: I, j: J, k: K,
      intensity: intensity,
      colorscale: colorscale,
      cmin: vmin,
      cmax: vmax,
      showscale: true,
      colorbar: { title: { text: kpiLabel }, thickness: 14, len: 0.6 },
      flatshading: true,
      opacity: 1.0,
      hovertext: hovertext,
      hoverinfo: 'text',
      lighting: { ambient: 0.7, diffuse: 0.6, specular: 0.05, roughness: 0.7 },
      lightposition: { x: 100, y: 200, z: 100 }
    };
  }

  function percentile(sorted, p) {
    if (!sorted.length) return 0;
    var idx = Math.min(sorted.length - 1, Math.max(0, Math.floor(p * (sorted.length - 1))));
    return sorted[idx];
  }

  function buildPlot() {
    var container = document.getElementById('optimization-plotly-3d');
    if (!container) return;
    if (typeof Plotly === 'undefined') {
      fallbackToPNG(container, scenarioIdFromURL());
      return;
    }
    var dataEl = document.getElementById('optimization-mesh-data');
    if (!dataEl) return;
    try {
      var payload = JSON.parse(dataEl.textContent);
      var cases = payload.cases || [];
      if (!cases.length) return;

      var kpiCol = payload.objective === 'max_nav' ? 'nav_musd' : 'lcoh_usd_per_kg';
      var kpiLabel = payload.objective === 'max_nav' ? 'NAV ($MUSD)' : 'LCOH ($USD/kg)';

      var stops = payload.color_stops;
      var stopsForScale = payload.color_reversed ? stops.slice().reverse() : stops;
      var colorscale = stopsForScale.map(function (c, i, arr) {
        return [i / (arr.length - 1), c];
      });

      /* Percentile cuts (5/95) — same as the matplotlib voxel plot —
         keep colour contrast robust against outliers. */
      var sortedVals = cases
        .map(function (c) { return c[kpiCol]; })
        .filter(function (v) { return v != null && !isNaN(v); })
        .slice()
        .sort(function (a, b) { return a - b; });
      var vmin = percentile(sortedVals, 0.05);
      var vmax = percentile(sortedVals, 0.95);

      var trace = buildVoxelTrace(cases, kpiCol, kpiLabel, colorscale, vmin, vmax);

      /* aspectmode='cube' equalises axis lengths so the rendered scene
         is an actual cube. Filled mesh3d faces + flatshading + WebGL
         depth buffer fix the painter's-algorithm overlap that affected
         the previous translucent scatter3d markers. */
      var layout = {
        scene: {
          xaxis: { title: 'Number of total stacks' },
          yaxis: { title: 'Cathode pressure (bar)' },
          zaxis: { title: 'Membrane thickness (μm)' },
          aspectmode: 'cube',
          camera: { eye: { x: 1.6, y: 1.6, z: 1.2 } }
        },
        margin: { l: 0, r: 0, b: 0, t: 0 },
        font: { family: 'system-ui, sans-serif' }
      };
      Plotly.newPlot(container, [trace], layout, {
        responsive: true, displaylogo: false
      });
    } catch (err) {
      console.error('Optimization Plotly render failed:', err);
      fallbackToPNG(container, scenarioIdFromURL());
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buildPlot);
  } else {
    buildPlot();
  }
})();
