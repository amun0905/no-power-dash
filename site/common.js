// Shared helpers for every page: header, units, data loading, chart defaults, tables, credits.
(() => {
  const cfg = window.NODASH_CONFIG || {};
  const params = new URLSearchParams(location.search);
  const BASE = (params.get("data") || cfg.DATA_BASE || "").replace(/\/$/, "");
  const TZ = "Europe/Oslo";

  // ---------- language: the pages are written in English; i18n-no.js holds the Norwegian text, looked up by the English ----------
  let LANG = "en";
  try { LANG = localStorage.getItem("nodash-lang") === "no" ? "no" : "en"; } catch (e) { /* storage blocked */ }
  if (["en", "no"].includes(params.get("lang"))) LANG = params.get("lang");
  const NB = LANG === "no", TEXT = (NB && window.NODASH_NO) || {}, DONE = new Set(Object.values(TEXT)), missing = new Set(), LOCALE = NB ? "nb-NO" : "en-GB";
  const lookup = (k) => {
    if (Object.hasOwn(TEXT, k)) return TEXT[k];
    if (NB && !DONE.has(k) && /[a-zæøå]{3}/i.test(k.replace(/<[^>]*>|\{\d+\}|øre|minus|per MW|TWh|kWh|^\S+ \d{4}$/g, ""))) missing.add(k);      // read by scripts/check_norwegian.py
    return k;
  };
  // tr("Year") or tr`week ${n}`, whose key is "week {0}"
  const tr = (s, ...v) => {
    if (!Array.isArray(s)) return NB && typeof s === "string" ? lookup(s) : s;
    const out = lookup(s.reduce((a, x, i) => a + (i ? `{${i - 1}}` : "") + x, "")).replace(/\{(\d+)\}/g, (_, i) => v[i]);
    if (NB) DONE.add(out);
    return out;
  };
  function translatePage() {
    document.documentElement.lang = NB ? "nb" : "en";
    if (!NB) return;
    const sel = "h2,h3,.fld > span,.unit,.note,.src,summary,details.method p,button,option,label,.prose p,.prose li";
    [...document.querySelectorAll(sel)].filter((e) => !e.querySelector(sel) || e.matches("p,li")).forEach((e) => { const k = e.innerHTML.replace(/\s+/g, " ").trim(), t = lookup(k); if (t !== k) e.innerHTML = t; });
    document.querySelectorAll("[aria-label]").forEach((e) => e.setAttribute("aria-label", tr(e.getAttribute("aria-label"))));
    const m = document.getElementById("meta"); if (m) m.textContent = tr(m.textContent);
    document.title = document.title.split(" · ").map((x) => tr(x)).join(" · ");
  }
  const quarter = (q) => NB ? q.replace(/^(\d{4}) Q(\d)$/, "$2. kv. $1") : q;

  const PAGES = [["index.html", "Overview"], ["prices.html", "Prices"], ["battery.html", "Battery"], ["hydro.html", "Hydro"],
                 ["households.html", "Households"], ["supply.html", "Supply & demand"], ["guide.html", "Guide"]];
  const ZONES = ["NO1", "NO2", "NO3", "NO4", "NO5"];
  const NAMES = { NO: "Norway", NO1: "NO1 East", NO2: "NO2 South-west", NO3: "NO3 Mid", NO4: "NO4 North", NO5: "NO5 West", SE1: "Sweden SE1", SE2: "Sweden SE2",
                  SE3: "Sweden SE3", SE4: "Sweden SE4", DK1: "Denmark DK1", DK2: "Denmark DK2", FI: "Finland", DE_LU: "Germany", NL: "Netherlands", GB: "Great Britain" };
  Object.keys(NAMES).forEach((k) => { NAMES[k] = tr(NAMES[k]); });
  const SHORT = { DE_LU: "DE" };
  const LINKED = { NO1: ["SE3"], NO2: ["DK1", "DE_LU", "GB", "NL"], NO3: ["SE2"], NO4: ["SE2", "SE1", "FI"], NO5: [] };

  // ---------- units: prices are stored in EUR/MWh with the day's NOK rate; 1 øre/kWh = 10 NOK/MWh ----------
  let UNIT = "ore";
  try { UNIT = localStorage.getItem("nodash-unit") === "eur" ? "eur" : "ore"; } catch (e) { /* storage blocked */ }
  if (["eur", "ore"].includes(params.get("unit"))) UNIT = params.get("unit");
  const pv = (eur, fx) => eur == null ? null : UNIT === "eur" ? eur : fx == null ? null : eur * fx / 10;
  const uP = () => UNIT === "eur" ? "€/MWh" : "øre/kWh";
  const dP = () => UNIT === "eur" ? 1 : 1;
  // battery earnings per MW: EUR, or NOK
  const mv = (eur, fx) => eur == null ? null : UNIT === "eur" ? eur : fx == null ? null : eur * fx;
  const uM = () => UNIT === "eur" ? "€" : "kr";
  const money = (v, d = 0) => v == null || Number.isNaN(v) ? "–" : UNIT === "eur" ? (v < 0 ? "−€" : "€") + num(Math.abs(v), d) : num(v, d) + " kr";

  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  // Colour follows the entity: Norway's zones always wear the first five slots, in order.
  const COLOR = { NO1: "--s1", NO2: "--s2", NO3: "--s3", NO4: "--s4", NO5: "--s5", NO: "--text-primary",
                  SE1: "--s6", SE2: "--s7", SE3: "--s8", FI: "--ref", DK1: "--s6", DE_LU: "--s7", GB: "--s8", NL: "--ref", SE4: "--ref", DK2: "--ref" };
  const color = (z) => css(COLOR[z] || "--ref");
  const slot = (i) => css("--s" + (i % 8 + 1));

  const F = (o, tz = TZ) => new Intl.DateTimeFormat(LOCALE, { timeZone: tz, ...o });
  const fmtHM = F({ hour: "2-digit", minute: "2-digit" }), fmtDT = F({ weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const fmtDayLocal = F({ day: "numeric", month: "short" });
  const fmtDay = F({ day: "numeric", month: "short" }, "UTC"), fmtDayY = F({ day: "numeric", month: "short", year: "numeric" }, "UTC"), fmtMonthY = F({ month: "short", year: "numeric" }, "UTC");
  const dms = (d) => Date.parse(d.length === 7 ? d + "-15T00:00:00Z" : d + "T00:00:00Z");
  const dayY = (d) => fmtDayY.format(dms(d)), monthY = (m) => fmtMonthY.format(dms(m));
  const num = (v, d = 1) => v == null || Number.isNaN(v) ? "–" : Number(v).toLocaleString(LOCALE, { minimumFractionDigits: d, maximumFractionDigits: d, signDisplay: "negative" }).replace("-", "−");
  const signed = (v, d = 1) => v == null || Number.isNaN(v) ? "–" : (Number(v.toFixed(d)) > 0 ? "+" : "") + num(v, d);
  const esc = (s) => s == null ? "" : String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const mean = (a) => { const v = a.filter((x) => x != null && !Number.isNaN(x)); return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null; };
  const sum = (a) => { const v = a.filter((x) => x != null); return v.length ? v.reduce((s, x) => s + x, 0) : null; };
  function rolling(a, w) {
    if (w <= 1) return a.slice();
    return a.map((_, i) => { const v = a.slice(Math.max(0, i - w + 1), i + 1).filter((x) => x != null); return a[i] == null || v.length < Math.ceil(w / 2) ? null : v.reduce((s, x) => s + x, 0) / v.length; });
  }
  const pairs = (t, a) => t.map((x, i) => [x, a[i] == null ? null : a[i]]);

  // ---------- header ----------
  let rerender = null;
  const keep = () => { const q = new URLSearchParams(); ["data", "unit", "lang"].forEach((k) => { if (params.get(k)) q.set(k, params.get(k)); }); const s = q.toString(); return s ? "?" + s : ""; };
  function header(active, opts = {}) {
    const nav = PAGES.map(([href, name]) => `<a href="${href === "index.html" ? "./" : href}${keep()}"${href === active ? ' aria-current="page"' : ""}>${esc(tr(name))}</a>`).join("");
    const el = document.querySelector("header");
    el.insertAdjacentHTML("afterbegin", `<h1>${tr("Norwegian Power Market")}</h1><nav class="tabs" aria-label="${tr("Pages")}">${nav}</nav>`);
    const tabs = el.querySelector("nav.tabs"), here = tabs.querySelector('[aria-current="page"]');
    if (here) tabs.scrollLeft = here.offsetLeft - tabs.offsetLeft - 40;
    if (opts.units !== false) {
      const [a, b] = opts.money ? ["kr", "€"] : ["øre/kWh", "€/MWh"];
      el.insertAdjacentHTML("beforeend", `<div class="seg" role="group" aria-label="${tr("Currency")}" id="unit-toggle"><button data-v="ore">${a}</button><button data-v="eur">${b}</button></div>`);
      const g = document.getElementById("unit-toggle"), mark = () => g.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.v === UNIT)));
      mark();
      g.addEventListener("click", (e) => {
        const b2 = e.target.closest("button"); if (!b2) return;
        UNIT = b2.dataset.v; mark();
        try { localStorage.setItem("nodash-unit", UNIT); } catch (err) { /* ignore */ }
        if (rerender) rerender();
      });
    }
  }
  function languageSwitch() {        // the choice goes in the address too, so a shared link opens in the same language
    document.querySelector("header").insertAdjacentHTML("beforeend", `<div class="seg" role="group" aria-label="${tr("Language")}" id="lang-toggle"><button data-v="no" lang="nb" title="Norsk" aria-label="Norsk" aria-pressed="${NB}">NO</button><button data-v="en" lang="en" title="English" aria-label="English" aria-pressed="${!NB}">EN</button></div>`);
    document.getElementById("lang-toggle").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b || b.dataset.v === LANG) return;
      try { localStorage.setItem("nodash-lang", b.dataset.v); } catch (err) { /* the address carries it */ }
      const u = new URL(location.href); u.searchParams.set("lang", b.dataset.v); location.replace(u);
    });
  }
  const applyUnits = () => document.querySelectorAll("[data-u]").forEach((e) => { e.textContent = e.dataset.u === "M" ? uM() : uP(); });

  // ---------- data ----------
  async function load(name) {
    const url = `${BASE}/${name}.json`, r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${name}.json: HTTP ${r.status}`);
    return r.json();
  }
  function banner(msg) { const b = document.getElementById("banner"); b.textContent = msg; b.style.display = msg ? "block" : "none"; }
  function footer(...datas) {
    const seen = new Map(); datas.filter(Boolean).forEach((d) => (d.sources || []).forEach((s) => seen.set(s.text, s.url)));
    const at = datas[0] && datas[0].generated_at ? tr`Built ${fmtDT.format(new Date(datas[0].generated_at))}, Norwegian time.` : "";
    document.getElementById("footer").innerHTML = `<p>${[...seen].map(([t, u]) => `<a href="${u}" target="_blank" rel="noopener">${esc(tr(t))}</a>`).join(" · ")}</p>` +
      `<p>${at} ${tr("Public data, shown as published; check the original source before relying on it.")} <a href="guide.html${keep()}#sources">${tr("Sources, methods and data freshness")}</a> · ` +
      `<a href="https://amun0905.github.io/gb-power-dash/">${tr("GB power dashboard")}</a> · <a href="https://amun0905.github.io/eu-gas-dash/">${tr("European gas dashboard")}</a></p>`;
    const m = document.getElementById("meta"); if (m) m.textContent = at ? tr`Updated ${fmtDT.format(new Date(datas[0].generated_at))}` : "";
  }
  async function paused() {        // set by the pipeline while history is being loaded
    try {
      const f = await load("backfill"), on = f.running && Date.now() - Date.parse(f.started) < 7 * 3600e3;
      let el = document.getElementById("paused-note");
      if (!on) { if (el) el.remove(); return; }
      if (!el) { el = document.createElement("div"); el.id = "paused-note"; el.className = "paused-note"; el.setAttribute("role", "status"); document.getElementById("banner").after(el); }
      el.textContent = tr("Updates are paused while historical data is being loaded. Figures catch up by themselves when it finishes.");
    } catch (e) { /* no flag, no notice */ }
  }
  async function boot(active, names, render, opts = {}) {
    translatePage(); header(active, opts); languageSwitch();
    let last = null;
    rerender = () => { if (last) { applyUnits(); render(...last); } };
    const run = async () => {
      try {
        const first = !last;
        last = await Promise.all(names.map(load));
        banner(""); applyUnits(); render(...last); footer(...last);
        if (first && location.hash) { const el = document.getElementById(location.hash.slice(1)); if (el) el.scrollIntoView(); }
      } catch (err) { console.error(err); banner(tr`Could not load the data (${err.message}). The pipeline may not have run yet.`); }
    };
    paused(); await run();
    if (cfg.REFRESH_MINUTES) setInterval(() => { run(); paused(); }, cfg.REFRESH_MINUTES * 60e3);
  }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => rerender && rerender());

  // ---------- charts ----------
  const charts = [];
  function chart(id) {
    const el = document.getElementById(id);
    let c = echarts.getInstanceByDom(el);
    if (!c) {
      c = echarts.init(el, null, { renderer: "svg" }); charts.push(c);
      const set = c.setOption.bind(c);
      c.setOption = (o) => { fitLegend(el, o); return set(o, true); };
    }
    return c;
  }
  function fitLegend(el, o) {      // legends wrap on narrow cards: push the plot down by the number of rows
    if (!o.legend || o.legend.show === false || !o.series) return;
    const names = (o.legend.data || o.series.map((s) => s.name)).filter(Boolean).map((n) => n.name || n);
    const w = Math.max(200, el.clientWidth - 10); let rows = 1, x = 0;
    names.forEach((n) => { const iw = 34 + String(n).length * 6.6; if (x + iw > w) { rows++; x = 0; } x += iw; });
    o.grid = { ...(o.grid || {}), top: 16 + rows * 22 };
  }
  addEventListener("resize", () => { charts.forEach((c) => c.resize()); clearTimeout(window._rz); window._rz = setTimeout(() => rerender && rerender(), 250); });

  const tipBox = () => ({ transitionDuration: 0, confine: true, backgroundColor: css("--surface-1"), borderColor: css("--border"), textStyle: { color: css("--text-primary"), fontSize: 12 } });
  function base(opts = {}) {
    const ink2 = css("--text-secondary"), grid = css("--grid"), muted = css("--text-muted");
    const xFmt = opts.x === "hour" ? (v) => fmtHM.format(v) : opts.x === "local" ? (v) => fmtDayLocal.format(v) : opts.x === "month" ? (v) => fmtMonthY.format(v) : (v) => fmtDay.format(v);
    return {
      animation: false, textStyle: { fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif", color: ink2 },
      grid: { left: 52, right: 18, top: opts.legend === false ? 14 : 40, bottom: 28 },
      legend: opts.legend === false ? { show: false } : { top: 0, left: 0, icon: "roundRect", itemWidth: 10, itemHeight: 10, itemGap: 12, inactiveColor: css("--border"), textStyle: { color: ink2, fontSize: 12 } },
      tooltip: { trigger: "axis", ...tipBox(), axisPointer: { type: "line", lineStyle: { color: muted, width: 1 } } },
      xAxis: { type: "time", axisLine: { lineStyle: { color: grid } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: 11, hideOverlap: true, formatter: xFmt } },
      yAxis: { type: "value", scale: !!opts.scale, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: 11, formatter: (v) => num(v, Math.abs(v) < 5 && v % 1 ? (v * 10 % 1 ? 2 : 1) : 0) }, splitLine: { lineStyle: { color: grid } } },
    };
  }
  const cat = (data, fmt, extra = {}) => ({ type: "category", data, axisTick: { show: false }, axisLine: { lineStyle: { color: css("--grid") } }, axisLabel: { color: css("--text-muted"), fontSize: 11, hideOverlap: true, formatter: fmt, ...extra } });
  const line = (name, data, c, extra = {}) => ({ name: tr(name), type: "line", data, showSymbol: false, symbolSize: 8, connectNulls: false, lineStyle: { width: 2, color: c, ...(extra.lineStyle || {}) }, itemStyle: { color: c }, ...Object.fromEntries(Object.entries(extra).filter(([k]) => k !== "lineStyle")) });
  const area = (name, data, c, stack = "s") => ({ name: tr(name), type: "line", stack, data, showSymbol: false, lineStyle: { width: 0 }, areaStyle: { color: c, opacity: .9 }, itemStyle: { color: c } });
  const bar = (name, data, c, stack, extra = {}) => ({ name: tr(name), type: "bar", stack, data, itemStyle: { color: c, borderColor: css("--surface-1"), borderWidth: stack ? .5 : 0, ...(stack ? {} : { borderRadius: [3, 3, 0, 0] }) }, barMaxWidth: 26, ...extra });
  const row = (marker, name, value) => `<div style="display:flex;gap:14px;justify-content:space-between"><span>${marker || ""}${esc(tr(name))}</span><b>${value}</b></div>`;
  function tip(title, fmt, opts = {}) {   // axis tooltip: title(x), then one row per series, largest first unless opts.keep
    return (ps) => {
      ps = (Array.isArray(ps) ? ps : [ps]).filter((p) => p.seriesName && !p.seriesName.startsWith("_"));
      if (!ps.length) return "";
      const val = (p) => Array.isArray(p.value) ? p.value[1] : p.value && p.value.value !== undefined ? p.value.value : p.value;
      let r = ps.filter((p) => val(p) != null); if (!opts.keep) r = r.sort((a, b) => val(b) - val(a));
      return `<div style="min-width:170px"><div style="margin-bottom:4px;color:${css("--text-secondary")}">${title(ps[0].axisValue, ps[0].dataIndex)}</div>${r.map((p) => row(p.marker, p.seriesName, fmt(val(p), p))).join("")}${opts.extra ? opts.extra(ps[0].dataIndex) : ""}</div>`;
    };
  }
  function hbar(id, rows, fmt, opts = {}) {   // rows: {name, v, color}, drawn top to bottom
    const o = base({ legend: false }), vals = rows.map((r) => r.v ?? 0), neg = Math.min(0, ...vals), pos = Math.max(0, ...vals), len = Math.max(...rows.map((r) => String(fmt(r.v)).length)), pad = (pos - neg) * (.05 + .034 * len) || 1;
    o.grid = { left: opts.left || 104, right: 14, top: 6, bottom: 6 };
    o.xAxis = { type: "value", show: false, min: neg ? neg - pad * 1.25 : 0, max: pos + pad };
    o.yAxis = { type: "category", inverse: true, data: rows.map((r) => r.name), axisTick: { show: false }, axisLine: { show: false, onZero: false }, axisLabel: { color: css("--text-primary"), fontSize: 12 } };
    o.tooltip = { ...tipBox(), trigger: "item", formatter: (p) => `<b>${esc(p.name)}</b><br>${opts.tip ? opts.tip(rows[p.dataIndex]) : fmt(p.value)}` };
    o.series = [{ type: "bar", barWidth: "58%", data: rows.map((r) => ({ value: r.v, itemStyle: { color: r.color, borderRadius: (r.v ?? 0) >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] }, label: { position: (r.v ?? 0) >= 0 ? "right" : "left" } })),
      label: { show: true, color: css("--text-secondary"), fontSize: 12, formatter: (p) => fmt(p.value) },
      markLine: neg ? { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: css("--text-muted"), type: "solid", width: 1 }, data: [{ xAxis: 0 }] } : undefined }];
    chart(id).setOption(o);
  }

  // ---------- tables and controls ----------
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-toggle-table]"); if (!b) return;
    const card = b.closest(".card"); card.classList.toggle("show-table");
    b.textContent = card.classList.contains("show-table") ? tr("Chart") : tr("Table");
    if (!card.classList.contains("show-table")) charts.forEach((c) => c.resize());
  });
  function setTable(cardId, head, rows) {      // rows: arrays of ready-made text
    const w = document.querySelector(`#${cardId} .table-wrap`); if (!w) return;
    const html = () => `<table><thead><tr>${head.map((h) => `<th>${esc(tr(h))}</th>`).join("")}</tr></thead><tbody>${rows.slice(0, 1500).map((r) => `<tr>${r.map((c) => `<td>${esc(TEXT[c] || c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    w.innerHTML = html();
  }
  function seg(id, onChange) {
    const g = document.getElementById(id);
    g.addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return;
      g.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); onChange(b.dataset.v); });
  }
  function select(id, options, value, onChange) {
    const s = document.getElementById(id);
    s.innerHTML = options.map(([v, t]) => `<option value="${v}">${esc(tr(t))}</option>`).join(""); s.value = value;
    s.addEventListener("change", () => onChange(s.value));
  }
  const kpi = (label, value, unit, sub, dot) => `<div class="kpi"><div class="label">${dot ? `<span class="dot" style="background:${dot}"></span>` : ""}${tr(label)}</div><div class="value">${value}<small>${unit}</small></div><div class="sub">${tr(sub)}</div></div>`;

  // sequential (one blue hue) and diverging (blue - grey - red) cell colours, with readable ink
  const dark = () => matchMedia("(prefers-color-scheme: dark)").matches;
  const mix = (a, b, t) => a.map((x, i) => Math.round(x + (b[i] - x) * t));
  const rgb = (c) => `rgb(${c.join(",")})`;
  const ink = (c) => (c[0] * 299 + c[1] * 587 + c[2] * 114) / 1000 > 140 ? "#0b0b0b" : "#ffffff";
  function seq(t) { t = Math.max(0, Math.min(1, t)); const c = dark() ? mix([32, 40, 52], [120, 178, 245], t) : mix([232, 241, 252], [20, 74, 145], t); return { bg: rgb(c), fg: ink(c) }; }
  function div(t) { t = Math.max(-1, Math.min(1, t)); const mid = dark() ? [56, 56, 53] : [240, 239, 236]; const c = t < 0 ? mix(mid, [42, 120, 214], -t) : mix(mid, [208, 59, 59], t); return { bg: rgb(c), fg: ink(c) }; }

  window.ND = { tr, missing, quarter, TZ, ZONES, NAMES, SHORT, LINKED, BASE, load, boot, chart, base, cat, line, area, bar, tip, tipBox, row, hbar, setTable, seg, select, kpi, seq, div, color, slot, css, pv, uP, dP, mv, uM, money,
                unit: () => UNIT, num, signed, esc, mean, sum, rolling, pairs, dms, dayY, monthY, fmtHM, fmtDT, fmtDay, fmtDayLocal, fmtDayY, keep };
})();
