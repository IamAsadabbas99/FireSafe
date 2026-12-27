/* charts.js - Chart.js defaults and the few chart shapes FireSafe uses. */
"use strict";

const Charts = (() => {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const COLORS = { bfs: css("--c-bfs"), dijkstra: css("--c-dijkstra"), astar: css("--c-astar"), edmonds_karp: css("--c-flow") };
  const NAMES = { bfs: "BFS", dijkstra: "Dijkstra", astar: "A*", edmonds_karp: "Edmonds-Karp" };
  const registry = new Map();

  Chart.defaults.font.family = css("--font");
  Chart.defaults.font.size = 13;
  Chart.defaults.color = css("--ink-2");
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.animation.duration = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 350;
  Object.assign(Chart.defaults.plugins.tooltip, { backgroundColor: css("--navy-900"), padding: 10, cornerRadius: 6, boxPadding: 5, usePointStyle: true });
  Object.assign(Chart.defaults.plugins.legend.labels, { usePointStyle: true, boxHeight: 7, padding: 14 });

  /** Writes the value at the end of each bar, so no reader depends on colour or gridlines. */
  const barValues = {
    id: "barValues",
    afterDatasetsDraw(chart, _args, options) {
      if (!options.format) return;
      const { ctx } = chart;
      ctx.save();
      ctx.font = `600 13px ${Chart.defaults.font.family}`;
      ctx.fillStyle = css("--ink");
      const horizontal = chart.options.indexAxis === "y";
      chart.data.datasets.forEach((set, i) => chart.getDatasetMeta(i).data.forEach((bar, j) => {
        const text = options.format(set.data[j], j);
        if (text === null) return;
        ctx.textAlign = horizontal ? "left" : "center";
        ctx.textBaseline = horizontal ? "middle" : "bottom";
        ctx.fillText(text, bar.x + (horizontal ? 6 : 0), bar.y - (horizontal ? 0 : 5));
      }));
      ctx.restore();
    },
  };

  function draw(canvas, config) {
    const element = typeof canvas === "string" ? document.querySelector(canvas) : canvas;
    registry.get(element)?.destroy();
    const chart = new Chart(element, config);
    registry.set(element, chart);
    return chart;
  }

  const grid = { color: "#e8edf4", drawTicks: false };
  const axis = (title, extra = {}) => ({ beginAtZero: true, grid, border: { display: false }, ticks: { padding: 8, maxTicksLimit: 6 },
    title: { display: Boolean(title), text: title }, ...extra });

  /** Round an axis maximum up to 1, 2, 2.5 or 5 times a power of ten. */
  function niceMax(value) {
    if (!value) return undefined;
    const power = 10 ** Math.floor(Math.log10(value));
    return [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map((m) => m * power).find((m) => m >= value);
  }

  /** One measure, one bar per category. */
  function bars(canvas, { labels, values, colors, format, title, horizontal = false, max }) {
    const value = axis(title, { grace: horizontal ? "18%" : "12%", max: niceMax(max) });
    const category = { grid: { display: false }, border: { color: css("--line-strong") } };
    return draw(canvas, {
      type: "bar",
      data: { labels, datasets: [{ data: values, backgroundColor: colors, borderRadius: 4, borderSkipped: "start", maxBarThickness: horizontal ? 20 : 54 }] },
      options: {
        indexAxis: horizontal ? "y" : "x",
        plugins: { legend: { display: false }, barValues: { format }, tooltip: { callbacks: { label: (c) => ` ${format(c.raw, c.dataIndex)}` } } },
        scales: horizontal ? { x: value, y: category } : { x: category, y: value },
      },
      plugins: [barValues],
    });
  }

  /** Several series over a numeric x axis. */
  function lines(canvas, { series, xTitle, yTitle, format = (v) => v, xFormat = (v) => v, points = true, yMax, stepped = false }) {
    return draw(canvas, {
      type: "line",
      data: { datasets: series.map((s) => ({ label: s.name, data: s.points, borderColor: s.color, backgroundColor: s.color, borderWidth: 2,
        pointRadius: points ? 4 : 0, pointHoverRadius: 5, pointBorderColor: "#fff", pointBorderWidth: 1.5, tension: 0, stepped, borderDash: s.dash })) },
      options: {
        parsing: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: series.length > 1, position: "top", align: "start" },
          tooltip: { callbacks: { title: (items) => xFormat(items[0].parsed.x), label: (c) => ` ${c.dataset.label}: ${format(c.parsed.y)}` } } },
        scales: { x: axis(xTitle, { type: "linear", grid: { display: false }, border: { display: true, color: css("--line-strong") } }), y: axis(yTitle, { max: niceMax(yMax) }) },
      },
    });
  }

  return { COLORS, NAMES, bars, lines, css };
})();
