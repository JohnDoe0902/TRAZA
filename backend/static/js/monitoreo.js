// Panel de monitoreo: dibuja los gráficos y actualiza las cifras sin recargar la página
(() => {
  const form = document.getElementById("filtros");
  const panel = document.getElementById("panel");
  const loading = document.getElementById("estado-carga");
  const failure = document.getElementById("error-carga");
  let applied = window.location.search.slice(1);
  let charts = [];
  let latest = 0;

  // Colores y letra salen del CSS (variables --tz-* de base.css): un solo lugar para cambiarlos
  const css = getComputedStyle(document.documentElement);
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  const theme = {
    first: token("--tz-chart-1", "#2f5bd3"),
    second: token("--tz-chart-2", "#1f9d63"),
    grid: token("--tz-chart-grid", "#eceef2"),
    text: token("--tz-ink-muted", "#5a6478"),
    surface: token("--tz-surface", "#ffffff"),
    font: getComputedStyle(document.body).fontFamily,
  };

  function chart(id, config) {
    const canvas = document.getElementById(id);
    if (canvas) charts.push(new Chart(canvas, config));
  }

  function draw() {
    // El color de cada leyenda va en data-color: sin estilos en línea, que una CSP bloquearía
    panel.querySelectorAll(".chart-key[data-color]").forEach((key) => {
      key.style.backgroundColor = key.dataset.color;
    });
    // Si el CDN no carga, las cifras siguen visibles
    if (!window.Chart) return;
    charts.forEach((item) => item.destroy());
    charts = [];
    Chart.defaults.animation = false;
    Chart.defaults.maintainAspectRatio = false;
    Chart.defaults.font.family = theme.font;
    Chart.defaults.color = theme.text;
    Chart.defaults.borderColor = theme.grid;
    const data = JSON.parse(document.getElementById("datos-graficos").textContent);
    const count = { beginAtZero: true, ticks: { precision: 0 } };

    for (const bar of data.bars) {
      chart(bar.id, {
        type: "bar",
        data: {
          // El valor va en la etiqueta para leerlo sin pasar el cursor
          labels: bar.labels.map((label, i) => `${label}: ${bar.values[i]}`),
          datasets: [{ data: bar.values, backgroundColor: theme.first, borderRadius: 4, maxBarThickness: 18 }],
        },
        options: {
          indexAxis: "y",
          plugins: { legend: { display: false } },
          scales: { x: count, y: { grid: { display: false } } },
        },
      });
    }

    const line = (label, values, color) => ({
      label, data: values, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 3,
    });
    chart("por-dia", {
      type: "line",
      data: {
        labels: data.daily.labels,
        datasets: [
          line("Registrados", data.daily.created, theme.first),
          line("Cerrados", data.daily.closed, theme.second),
        ],
      },
      options: { interaction: { mode: "index", intersect: false }, scales: { y: count } },
    });

    chart("por-proveedor", {
      type: "doughnut",
      data: {
        labels: data.providers.map((item) => item.label),
        datasets: [{
          data: data.providers.map((item) => item.value),
          backgroundColor: data.providers.map((item) => item.color),
          borderColor: theme.surface,
          borderWidth: 2,
        }],
      },
      options: { cutout: "62%", plugins: { legend: { display: false } } },
    });
  }

  async function refresh() {
    const request = ++latest;
    loading.classList.remove("d-none");
    panel.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(`/monitoreo/panel?${applied}`);
      // La sesión venció: que la página muestre el inicio de sesión
      if (response.redirected) return window.location.reload();
      if (!response.ok) throw new Error(response.status);
      const html = await response.text();
      // Llegó tarde: ya se pidió otro filtro
      if (request !== latest) return;
      panel.innerHTML = html;
      document.getElementById("exportar").href = document.getElementById("actualizado").dataset.export;
      failure.classList.add("d-none");
      draw();
    } catch {
      if (request === latest) failure.classList.remove("d-none");
    } finally {
      if (request === latest) {
        loading.classList.add("d-none");
        panel.removeAttribute("aria-busy");
      }
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = new URLSearchParams(new FormData(form));
    for (const [key, value] of [...query]) if (!value) query.delete(key);
    applied = query.toString();
    window.history.replaceState(null, "", applied ? `/monitoreo?${applied}` : "/monitoreo");
    refresh();
  });

  draw();
  setInterval(refresh, Number(panel.dataset.refresh) * 1000);
})();
