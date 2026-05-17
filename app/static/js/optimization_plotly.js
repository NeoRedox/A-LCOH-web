/* Optimization 3D voxel viewer — Plotly scatter3d rendering.

   Reads inline <script id="optimization-mesh-data"> JSON payload:
     - cases: list of {membrane_name, cathode_pressure_bar, n_total_stacks,
                       membrane_thickness_um, lcoh_usd_per_kg, nav_musd,
                       electricity_LCOH_contribution, ...}
     - objective: "min_lcoh" | "max_nav"
     - objective_label: human-readable
     - color_stops: ["#F5F5F5", "#FEA183", "#FD6231", "#3D3D3D"]
     - color_reversed: bool (true for min_lcoh)

   Renders into #optimization-plotly-3d. On failure, falls back to a static
   PNG <img>. All errors caught — never throws to the page. */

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

      var xs = cases.map(function (c) { return c.n_total_stacks; });
      var ys = cases.map(function (c) { return c.cathode_pressure_bar; });
      var zs = cases.map(function (c) { return c.membrane_thickness_um; });
      var kpiCol = payload.objective === 'max_nav' ? 'nav_musd' : 'lcoh_usd_per_kg';
      var kpiLabel = payload.objective === 'max_nav' ? 'NAV ($MUSD)' : 'LCOH ($USD/kg)';
      var vals = cases.map(function (c) { return c[kpiCol]; });

      var stops = payload.color_stops;
      var stopsForScale = payload.color_reversed ? stops.slice().reverse() : stops;
      var colorscale = stopsForScale.map(function (c, i, arr) {
        return [i / (arr.length - 1), c];
      });

      var trace = {
        type: 'scatter3d',
        mode: 'markers',
        x: xs, y: ys, z: zs,
        marker: {
          size: 7,
          color: vals,
          colorscale: colorscale,
          showscale: true,
          colorbar: { title: { text: kpiLabel }, thickness: 14, len: 0.6 },
          opacity: 1.0,
          symbol: 'circle',
          line: { color: '#3D3D3D', width: 0.3 }
        },
        text: cases.map(function (c) {
          return c.membrane_name + '<br>' +
            (c.cathode_pressure_bar || 0).toFixed(1) + ' bar, ' +
            c.n_total_stacks + ' stacks<br>' +
            'LCOH: ' + (c.lcoh_usd_per_kg != null ? c.lcoh_usd_per_kg.toFixed(2) : '—') + ' $/kg<br>' +
            'NAV: ' + (c.nav_musd != null ? c.nav_musd.toFixed(2) : '—') + ' M$';
        }),
        hoverinfo: 'text'
      };
      /* aspectmode 'cube' forces equal-length axes regardless of data range,
         so the rendered scene looks like an actual cube instead of a stretched
         box. With opacity 1.0 + small markers, Plotly's WebGL depth buffer
         orders far-vs-near correctly (translucent points were the symptom of
         the painter's-algorithm fallback). */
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
