/* Results viewer. Reads data/pareto.json, data/shadow.json, data/live_shadow.json and data/spend.json.
   No libraries: tables and SVG charts are built here. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const nn = (x) => x == null || Number.isNaN(x);
  const pct = (x, d = 0) => (nn(x) ? "n/a" : `${(100 * x).toFixed(d)}%`);
  const pp = (x, d = 1) => (nn(x) ? "n/a" : `${x >= 0 ? "+" : "−"}${Math.abs(100 * x).toFixed(d)} pts`);
  const usd = (x, d = 4) => (nn(x) ? "n/a" : `$${Number(x).toFixed(d)}`);
  const f1 = (x, d = 1) => (nn(x) ? "n/a" : Number(x).toFixed(d));
  const ci = (pair, fmt = pct) => (pair ? `<span class="ci">${fmt(pair[0])} to ${fmt(pair[1])}</span>` : "");
  const MODEL_LABEL = { "haiku-5.5": "Haiku 5.5", "sonnet-5.5": "Sonnet 5.5", "qwen3-32b": "Qwen3-32B", "qwen3-235b": "Qwen3-235B", "nova-lite": "Nova Lite" };
  const label = (c) => { const [m, p] = c.split("/"); return `${MODEL_LABEL[m] || m}, ${p.replace("-nodate", " prompt without the date")}${p.includes("nodate") ? "" : " prompt"}`; };
  const short = (c) => { const [m, p] = c.split("/"); return `${MODEL_LABEL[m] || m} ${p}`; };
  const DET_LABEL = { cusum: "CUSUM", sprt: "SPRT (one-shot)", nightly_day: "Nightly test, that day", nightly_cumulative: "Nightly test, cumulative" };

  /* ------------------------------------------------------------ theme and contents rail */
  $(".theme").addEventListener("click", () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("theme", t); } catch (e) { /* private mode */ }
  });
  const links = [...document.querySelectorAll(".side-list a")];
  const targets = links.map((a) => document.getElementById(a.getAttribute("href").slice(1)));
  const onScroll = () => {
    const y = window.scrollY + 140;
    let cur = 0;
    targets.forEach((t, i) => { if (t && t.offsetTop <= y) cur = i; });
    links.forEach((a, i) => a.classList.toggle("on", i === cur));
    const h = document.documentElement.scrollHeight - innerHeight;
    const p = h > 0 ? Math.min(1, window.scrollY / h) : 0;
    $(".side-bar i").style.transform = `scaleX(${p})`;
    $(".side-pct").textContent = `${Math.round(p * 100)}%`;
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  const table = (head, rows) =>
    `<div class="tablewrap"><table><thead><tr>${head.map((h) => `<th${h.r ? ' class="r"' : ""} scope="col">${h.t ?? h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  let figN = 2;
  const tfig = (head, rows, cap) => `<figure class="fig">${table(head, rows)}<figcaption><b>Figure ${++figN}.</b> ${cap}</figcaption></figure>`;
  const seg = (sel, key, state, onChange) => {
    $(sel).addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      state[key] = b.dataset[key];
      [...$(sel).querySelectorAll("button")].forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      onChange();
    });
  };

  /* ------------------------------------------------------------ Figure 1: Pareto plane */
  let P = null;
  const st = { x: "cost_per_task", rule: "0", cloud: "on", zoom: "all", sel: null };

  function drawPareto() {
    const W = Math.max(340, Math.min(900, $("#pareto-chart").clientWidth || 720));
    const H = W < 560 ? 360 : 440, m = { l: W < 560 ? 46 : 62, r: 12, t: 18, b: 52 };
    const rule = P.rules[+st.rule];
    // "top": only the configurations within reach of the target, on a 0.85-1.0 accuracy axis
    const cs = st.zoom === "top" ? P.configs.filter((c) => c.accuracy_ci[1] >= 0.85) : P.configs;
    const xs = cs.map((c) => c[st.x]).concat(cs.flatMap((c) => c[`${st.x}_ci`]));
    const ys = cs.map((c) => c.accuracy).concat(cs.flatMap((c) => c.accuracy_ci));
    const lx0 = Math.log10(Math.min(...xs) * 0.62), lx1 = Math.log10(Math.max(...xs) * 1.3);
    const y0 = st.zoom === "top" ? Math.max(0, Math.floor((Math.min(...ys) - 0.01) * 50) / 50) : Math.max(0, Math.floor((Math.min(...ys) - 0.04) * 10) / 10);
    const y1 = Math.min(1, Math.ceil((Math.max(...ys) + 0.02) * 20) / 20);
    const ystep = y1 - y0 <= 0.25 ? 0.02 : 0.1;
    const X = (v) => m.l + ((Math.log10(v) - lx0) / (lx1 - lx0)) * (W - m.l - m.r);
    const Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);
    let g = "";
    // grid: decades and 2x/5x ticks on the log axis
    const ticks = [];
    for (let e = Math.floor(lx0); e <= Math.ceil(lx1); e++) [1, 2, 5].forEach((k) => { const v = k * 10 ** e; if (Math.log10(v) >= lx0 && Math.log10(v) <= lx1) ticks.push(v); });
    g += `<g class="grid">${ticks.map((v) => `<line x1="${X(v)}" x2="${X(v)}" y1="${m.t}" y2="${H - m.b}"/>`).join("")}`;
    for (let v = y0; v <= y1 + 1e-9; v += ystep) g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    // tick labels: skip one that would touch the previous label
    const tickLab = (v) => (v >= 0.01 ? "$" + v.toFixed(2) : v >= 0.001 ? "$" + v.toFixed(3) : "$" + v.toFixed(4));
    let lastR = -1e9;
    const shown = ticks.filter((v) => {
      const half = (tickLab(v).length * 6.6) / 2;
      if (X(v) - half < lastR + 8) return false;
      lastR = X(v) + half;
      return true;
    });
    g += `</g><g class="axis">${shown.map((v) => `<text x="${X(v)}" y="${H - m.b + 18}" text-anchor="middle">${tickLab(v)}</text>`).join("")}`;
    for (let v = y0; v <= y1 + 1e-9; v += ystep) g += `<text x="${m.l - 10}" y="${Y(v) + 4}" text-anchor="end">${Math.round(v * 100)}%</text>`;
    g += `<text class="axis-title" x="${(m.l + W - m.r) / 2}" y="${H - 10}" text-anchor="middle">${st.x === "cost_per_task" ? "cost per task, USD (log scale)" : "cost per correct task, USD (log scale)"}</text>`;
    g += `<text class="axis-title" transform="translate(14 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle">accuracy</text></g>`;
    // bootstrap cloud (cost per task only; the cloud for cost per correct is the ratio of the two)
    if (st.cloud === "on") {
      cs.forEach((c) => {
        const cl = P.bootstrap_cloud[c.config];
        if (!cl) return;
        const xv = st.x === "cost_per_task" ? cl.cost_per_task : cl.cost_per_task.map((v, i) => (cl.accuracy[i] > 0 ? v / cl.accuracy[i] : null));
        g += `<g class="cloud${c.config === rule.selected ? " sel" : ""}">${xv.map((v, i) => (v && cl.accuracy[i] >= y0 ? `<circle cx="${X(v).toFixed(1)}" cy="${Y(cl.accuracy[i]).toFixed(1)}" r="2.4"/>` : "")).join("")}</g>`;
      });
    }
    // target line
    const tY = Y(rule.target_accuracy);
    g += `<line class="target" x1="${m.l}" x2="${W - m.r}" y1="${tY}" y2="${tY}"/><text class="target-l halo" x="${W - m.r - 4}" y="${tY + 15}" text-anchor="end">target ${pct(rule.target_accuracy, 1)}</text>`;
    // frontier: staircase through the non-dominated points, by cost
    const fr = cs.filter((c) => c.on_frontier).sort((a, b) => a.cost_per_task - b.cost_per_task);
    if (st.x === "cost_per_task" && fr.length) {
      let d = `M${X(fr[0].cost_per_task)},${Y(fr[0].accuracy)}`;
      for (let i = 1; i < fr.length; i++) d += `H${X(fr[i].cost_per_task)}V${Y(fr[i].accuracy)}`;
      g += `<path class="front" d="${d}"/>`;
    }
    // labels: greedy placement, trying four corners and then moving down until no box overlaps
    const placed = cs.map((c) => ({ x: X(c[st.x]) - 8, y: Y(c.accuracy) - 8, w: 16, h: 16 }));
    placed.push({ x: W - m.r - 100, y: Y(rule.target_accuracy) + 3, w: 100, h: 14 });
    // lines a label must not sit on: the target line and the frontier's segments
    placed.push({ x: m.l, y: tY - 2, w: W - m.l - m.r, h: 4 });
    if (st.x === "cost_per_task") {
      for (let i = 1; i < fr.length; i++) {
        const xa = X(fr[i - 1].cost_per_task), xb = X(fr[i].cost_per_task), ya = Y(fr[i - 1].accuracy), yb = Y(fr[i].accuracy);
        placed.push({ x: xa, y: ya - 2, w: xb - xa, h: 4 });
        placed.push({ x: xb - 2, y: Math.min(ya, yb), w: 4, h: Math.abs(yb - ya) });
      }
    }
    const marks = cs.map((c) => ({ c, x: X(c[st.x]), y: Y(c.accuracy) }));
    const boxes = cs.map((c) => {
      const x = X(c[st.x]), y = Y(c.accuracy), w = short(c.config).length * 6.4 + 4, h = 13;
      const tries = [[12, 4], [-12, 4], [12, -9], [12, 17], [-12, -9], [-12, 17], [12, 30], [-12, 30], [12, -22], [-12, -22]];
      for (const dy of [44, -36, 58, -50, 72, -64]) tries.push([18, dy], [-18, dy]);
      let best = null;
      for (const [dx, dy] of tries) {
        const x0 = dx > 0 ? x + dx : x + dx - w, y0 = y + dy - 10;
        if (x0 < m.l || x0 + w > W - 2) continue;
        const hit = placed.some((b) => x0 < b.x + b.w && x0 + w > b.x && y0 < b.y + b.h && y0 + h > b.y);
        // the nearest end of the label must be closer to its own mark than to any other mark
        const ax = dx > 0 ? x0 : x0 + w, ay = y0 + h / 2;
        const dOwn = Math.hypot(ax - x, ay - y);
        const ambiguous = marks.some((q) => q.c !== c && Math.hypot(ax - q.x, ay - q.y) < dOwn);
        if (ambiguous) continue;
        if (!hit) { best = { x: x0, y: y0, w, h, anchor: dx > 0 ? "start" : "end", tx: x + dx, ty: y + dy }; break; }
      }
      if (!best) best = { x: x + 12, y: y - 19, w, h, anchor: "start", tx: x + 12, ty: y - 9 };
      // a label that is not beside its mark gets a leader line to the nearest point of its box
      best.lead = Math.abs(best.ty - y) > 20;
      best.px = x;
      best.py = y;
      placed.push(best);
      return best;
    });
    // points
    cs.forEach((c, ci) => {
      const x = X(c[st.x]), y = Y(c.accuracy);
      const [xl, xh] = c[`${st.x}_ci`], [yl, yh] = c.accuracy_ci;
      const isFull = c.config.endsWith("/full");
      const cls = `pt${c.on_frontier && st.x === "cost_per_task" ? " front" : ""}${isFull ? " full" : ""}${st.sel === c.config ? " on" : ""}`;
      const shape = isFull ? `<circle class="m" cx="${x}" cy="${y}" r="6.5"/>` : `<rect class="m" x="${x - 6}" y="${y - 6}" width="12" height="12"/>`;
      const ring = c.config === rule.selected ? `<circle class="ring" cx="${x}" cy="${y}" r="13"/>` : "";
      const lb = boxes[ci];
      g += `<g class="${cls}" tabindex="0" role="button" data-c="${esc(c.config)}" aria-label="${esc(label(c.config))}: accuracy ${pct(c.accuracy, 1)}, ${st.x === "cost_per_task" ? "cost per task" : "cost per correct task"} ${usd(c[st.x], 5)}">
        <line class="ci" x1="${X(xl)}" x2="${X(xh)}" y1="${y}" y2="${y}"/><line class="ci" x1="${x}" x2="${x}" y1="${Y(yl)}" y2="${Y(yh)}"/>
        ${ring}${shape}</g>`;
    });
    g += boxes
      .filter((b) => b.lead)
      .map((b) => {
        const qx = Math.max(b.x, Math.min(b.px, b.x + b.w)), qy = Math.max(b.y, Math.min(b.py, b.y + b.h));
        return `<line class="leader" x1="${b.px}" y1="${b.py}" x2="${qx}" y2="${qy}"/>`;
      })
      .join("");
    g += cs.map((c, ci) => `<text class="lbl halo${c.on_frontier ? "" : " soft"}" x="${boxes[ci].tx}" y="${boxes[ci].ty}" text-anchor="${boxes[ci].anchor}" aria-hidden="true">${esc(short(c.config))}</text>`).join("");
    $("#pareto-chart").innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Accuracy against ${st.x === "cost_per_task" ? "cost per task" : "cost per correct task"} for each configuration">${g}</svg>`;
    $("#pareto-chart").querySelectorAll(".pt").forEach((el) => {
      const pick = () => { st.sel = el.dataset.c; drawPareto(); drawBars(); drawDetail(); };
      el.addEventListener("click", pick);
      el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    });
  }

  function drawBars() {
    const rule = P.rules[+st.rule];
    const rows = P.configs.map((c) => ({ c: c.config, s3: rule.selection_share[c.config] || 0, s1: rule.selection_share_single_run[c.config] || 0 }))
      .sort((a, b) => b.s3 - a.s3 || b.s1 - a.s1);
    $("#bars").innerHTML = rows.map((r) => `<li class="${st.sel === r.c ? "on" : ""}" data-c="${esc(r.c)}" title="${esc(label(r.c))}"><span>${esc(short(r.c))}</span><span class="track"><i class="b3" style="width:${(100 * r.s3).toFixed(1)}%"></i><i class="b1" style="width:${(100 * r.s1).toFixed(1)}%"></i></span><span class="v"><b>${pct(r.s3)}</b><br>${pct(r.s1)}</span></li>`).join("");
    $("#bars").querySelectorAll("li").forEach((li) => li.addEventListener("click", () => { st.sel = li.dataset.c; drawPareto(); drawBars(); drawDetail(); }));
    const runs = rule.selected_by_each_single_run;
    $("#stab-sub").innerHTML = `Rule: ${esc(rule.rule)}. Share of ${P.bootstrap.B} bootstrap replicates in which the rule picks each configuration. Filled bar: all runs per task. Outlined bar: one run per task. Each single recorded run picked: ${runs.map((r) => esc(short(r))).join(", ")}.`;
  }

  function drawDetail() {
    const c = P.configs.find((x) => x.config === (st.sel || P.rules[+st.rule].selected));
    if (!c) return;
    const dom = P.accuracy_by_domain[c.config] || {};
    const pair = P.paired_vs_selected.find((p) => p.config === c.config);
    $("#detail").innerHTML = `<h4>${esc(label(c.config))}</h4><dl class="kv">
      <dt>accuracy</dt><dd>${pct(c.accuracy, 1)} (${pct(c.accuracy_ci[0], 1)} to ${pct(c.accuracy_ci[1], 1)})</dd>
      ${pair ? `<dt>minus selected</dt><dd>${pp(pair.delta)} (${pp(pair.ci[0])} to ${pp(pair.ci[1])})</dd>` : ""}
      <dt>cost per task</dt><dd>${usd(c.cost_per_task, 5)}</dd>
      <dt>cost per correct</dt><dd>${usd(c.cost_per_correct, 5)}</dd>
      <dt>latency p50 / p95</dt><dd>${f1(c.latency_p50_s)} / ${f1(c.latency_p95_s)} s</dd>
      <dt>side effects</dt><dd>${pct(c.side_effect_rate, 1)} of episodes</dd>
      <dt>model calls per task</dt><dd>${f1(c.model_calls_per_task)}</dd>
      <dt>runs per task</dt><dd>${Math.round(c.episodes / P.tasks)}</dd>
      ${Object.entries(dom).map(([d, v]) => `<dt>${esc(d.replace(/_/g, " "))}</dt><dd>${pct(v)}</dd>`).join("")}
    </dl>`;
  }

  function renderPareto() {
    $("#rule-seg").innerHTML = P.rules.map((r, i) => `<button type="button" data-rule="${i}" aria-pressed="${i === 0}">${r.kind === "relative" ? `${Math.round(r.fraction * 100)}% of best` : `${Math.round(r.fraction * 100)}% absolute`}</button>`).join("");
    const redraw = () => { drawPareto(); drawBars(); drawDetail(); };
    seg("#x-seg", "x", st, redraw);
    seg("#rule-seg", "rule", st, () => { st.sel = null; redraw(); });
    seg("#cloud-seg", "cloud", st, redraw);
    seg("#zoom-seg", "zoom", st, redraw);
    redraw();
    $("#fig1-cap").textContent = `Accuracy against cost on ${P.tasks} WorkBench tasks (${P.templates} templates), 95% template-bootstrap intervals on both axes, ${P.bootstrap.B} replicates. Prices: ${P.price_source}, read on ${P.prices_read_on}.`;
  }

  function renderConfigs() {
    const rows = [...P.configs].sort((a, b) => a.cost_per_task - b.cost_per_task).map((c) => `<tr class="${c.config === P.selected ? "hl" : ""}">
      <td>${esc(short(c.config))}<span class="ci">${[c.on_frontier ? "on the frontier" : "", Math.round(c.episodes / P.tasks) === 1 ? "1 run per task" : ""].filter(Boolean).join(", ")}</span></td>
      <td class="r">${pct(c.accuracy, 1)}${ci(c.accuracy_ci)}</td>
      <td class="r">${usd(c.cost_per_task, 5)}${ci(c.cost_per_task_ci, (x) => usd(x, 5))}</td>
      <td class="r">${usd(c.cost_per_correct, 5)}${ci(c.cost_per_correct_ci, (x) => usd(x, 5))}</td>
      <td class="r">${f1(c.latency_p50_s)} / ${f1(c.latency_p95_s)} s</td>
      <td class="r">${pct(c.side_effect_rate, 1)}</td>
      <td class="r">${pct(c.selection_share)}</td></tr>`);
    $("#configs-out").innerHTML = tfig(["Configuration", { t: "Accuracy", r: 1 }, { t: "Cost / task", r: 1 }, { t: "Cost / correct", r: 1 }, { t: "Latency p50/p95", r: 1 }, { t: "Side effects", r: 1 }, { t: "Selected", r: 1 }], rows,
      `Sorted by cost per task; 3 runs per task unless marked. Latency is the model time of an episode (sum of successful call durations), excluding throttling waits. Side effects: incorrect episodes that changed a database. The highlighted row is the selection under the primary rule.`);
  }

  function renderErrors() {
    const cats = P.error_categories.filter((k) => P.configs.some((c) => P.errors[c.config][k] > 0));
    const rows = cats.map((k) => `<tr><td class="cat">${esc(k)}</td>${P.configs.map((c) => `<td class="r">${P.errors[c.config][k]}</td>`).join("")}</tr>`);
    const head = ["Category"].concat(P.configs.map((c) => { const [mm, pr] = c.config.split("/"); return { t: `${esc(MODEL_LABEL[mm] || mm)}<br>${esc(pr)}`, r: 1 }; }));
    let h = `<div class="dense">${tfig(head, rows, "Failed episodes by category, summed over runs.")}</div>`;
    h += `<ul class="trace-links">${P.traces.map((t) => `<li><a href="data/traces/${esc(t.file.split("/").pop())}">${esc(t.category)}: ${esc(short(t.config))}, ${esc(t.task_id)}</a></li>`).join("")}</ul>`;
    $("#errors-out").innerHTML = h;
  }

  /* ------------------------------------------------------------ Figure 2: shadow timeline */
  let RUNS = [];
  const tl = { run: "0" };

  function liveRun(L, name) {
    // The CUSUM is updated in the order pairs complete; each update is placed at the latest
    // replay time reached so far, so the path moves forward in time.
    const ev = [...L.events].sort((a, b) => a.completion - b.completion);
    let tmax = 0;
    const steps = [];
    ev.forEach((e) => {
      tmax = Math.max(tmax, e.replay_t_s / 3600);
      if (e.inc_correct !== e.cand_correct) steps.push({ t: tmax, s: e.cusum, x: +!e.cand_correct });
    });
    const alarm = L.alarm_replay_t_h;
    const horizon = alarm != null ? Math.min(L.days * 24, Math.max(8, Math.ceil(tmax + 1))) : L.days * 24;
    const aa = L.incumbent === L.candidate;
    return {
      name,
      desc: aa
        ? `incumbent and candidate both ${label(L.incumbent)}, called separately on Bedrock; replayed ${L.days} days at ${L.speedup}x`
        : `incumbent ${label(L.incumbent)}; candidate ${label(L.candidate)}; replayed at ${L.speedup}x, stopped at the alarm`,
      horizon,
      end: alarm != null ? tmax : null,
      onset: 0,
      h: L.h,
      alarm,
      requests: L.events.map((e) => ({ t: e.replay_t_s / 3600, inc: +e.inc_correct, cand: +e.cand_correct })),
      cusum: steps,
    };
  }

  function runsFrom(S, L, LA) {
    const out = [];
    if (L && L.events && L.events.length) out.push(liveRun(L, "Live: prompt without the date"));
    if (LA && LA.events && LA.events.length) out.push(liveRun(LA, "Live: A/A control"));
    const ex = S.example_replay;
    if (ex) {
      out.push({
        name: `Replay: ${Math.round(ex.delta * 100)}-point regression`,
        desc: `incumbent and candidate both ${label(S.incumbent)} from different recorded runs; candidate successes turned into failures from the onset`,
        horizon: 7 * 24,
        onset: ex.onset_h,
        h: ex.h,
        alarm: ex.alarms_h.cusum,
        requests: ex.requests.map((r) => ({ t: r.t_h, inc: r.inc, cand: r.cand })),
        cusum: ex.cusum.map((c) => ({ t: c.t_h, s: c.s, x: c.x })),
      });
    }
    return out;
  }

  function drawTimeline(cut) {
    const R = RUNS[+tl.run];
    if (!R) return;
    const W = Math.max(340, Math.min(1000, $("#timeline-chart").clientWidth || 960));
    const H = W < 560 ? 300 : 330, m = { l: 54, r: 12, t: 16, b: 38 };
    const laneH = 70, gap = 26;
    const T = R.horizon;
    const X = (t) => m.l + (t / T) * (W - m.l - m.r);
    const sMax = Math.max(R.h * 1.25, ...R.cusum.map((c) => c.s), 1);
    const cy0 = m.t + laneH + gap, cy1 = H - m.b;
    const Yc = (s) => cy1 - (s / sMax) * (cy1 - cy0);
    const tCut = cut == null ? T : cut;
    let g = "";
    // night shading (00-08 UTC) per day
    for (let d = 0; d < Math.ceil(T / 24); d++) g += `<rect class="night" x="${X(d * 24)}" y="${m.t}" width="${X(Math.min(T, d * 24 + 8)) - X(d * 24)}" height="${cy1 - m.t}"/>`;
    g += `<g class="grid">`;
    for (let d = 0; d <= Math.ceil(T / 24); d++) g += `<line x1="${X(Math.min(T, d * 24))}" x2="${X(Math.min(T, d * 24))}" y1="${m.t}" y2="${cy1}"/>`;
    g += `</g><g class="axis">`;
    if (T <= 24) {
      const step = T <= 12 ? 2 : 4;
      for (let hh = 0; hh <= T; hh += step) g += `<text x="${X(hh)}" y="${H - m.b + 18}" text-anchor="middle">${hh} h</text>`;
    } else {
      for (let d = 0; d < Math.ceil(T / 24); d++) g += `<text x="${X(d * 24 + 12)}" y="${H - m.b + 18}" text-anchor="middle">${W < 560 ? "" : "day "}${d + 1}</text>`;
    }
    g += `<text class="lane-l" x="${m.l - 8}" y="${m.t + laneH / 2 + 3}" text-anchor="end">pairs</text><text class="lane-l" x="${m.l - 8}" y="${(cy0 + cy1) / 2}" text-anchor="end">CUSUM</text></g>`;
    // request lane: agreeing pairs as short grey ticks, disagreements as long coloured ticks
    const mid = m.t + laneH / 2;
    R.requests.forEach((r) => {
      if (r.t > tCut) return;
      const x = X(r.t).toFixed(1);
      if (r.inc === r.cand) g += `<line class="tick-ok" x1="${x}" x2="${x}" y1="${mid - 6}" y2="${mid + 6}"/>`;
      else if (r.cand === 0) g += `<line class="tick-c" x1="${x}" x2="${x}" y1="${m.t}" y2="${mid}"/>`;
      else g += `<line class="tick-i" x1="${x}" x2="${x}" y1="${mid}" y2="${m.t + laneH}"/>`;
    });
    // CUSUM path (step function)
    const pts = R.cusum.filter((c) => c.t <= tCut);
    let d = `M${X(0)},${Yc(0)}`;
    pts.forEach((c) => { d += `H${X(c.t).toFixed(1)}V${Yc(c.s).toFixed(1)}`; });
    const tEnd = Math.min(tCut, R.end ?? T);
    d += `H${X(tEnd)}`;
    g += `<path class="cus-area" d="${d}V${Yc(0)}H${X(0)}Z"/><path class="cus" d="${d}"/>`;
    if (R.end != null && R.end < T && tCut > R.end) g += X(R.end) + 85 > W - m.r ? `<text class="lbl soft halo" x="${X(R.end) - 5}" y="${cy1 - 6}" text-anchor="end">run stopped</text>` : `<text class="lbl soft" x="${X(R.end) + 5}" y="${cy1 - 6}">run stopped</text>`;
    g += `<line class="thr" x1="${m.l}" x2="${W - m.r}" y1="${Yc(R.h)}" y2="${Yc(R.h)}"/><text class="lbl soft halo" x="${m.l + 4}" y="${Yc(R.h) - 6}">threshold h = ${R.h.toFixed(2)}</text>`;
    if (R.onset > 0) g += `<line class="onset" x1="${X(R.onset)}" x2="${X(R.onset)}" y1="${m.t}" y2="${cy1}"/><text class="lbl" x="${X(R.onset) + 5}" y="${cy0 - 8}">regression starts</text>`;
    if (R.alarm != null && R.alarm <= tCut) g += `<line class="alarm-l" x1="${X(R.alarm)}" x2="${X(R.alarm)}" y1="${m.t}" y2="${cy1}"/><text class="alarm-t halo" x="${X(R.alarm) + 5}" y="${cy0 + 12}">alarm</text>`;
    if (cut != null) g += `<line class="cursor" x1="${X(tCut)}" x2="${X(tCut)}" y1="${m.t}" y2="${cy1}"/>`;
    $("#timeline-chart").innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(R.name)}: shadowed requests and CUSUM over time">${g}</svg>`;
    // readout
    const seen = R.requests.filter((r) => r.t <= tCut);
    const b = seen.filter((r) => r.inc === 1 && r.cand === 0).length, c = seen.filter((r) => r.inc === 0 && r.cand === 1).length;
    const s = pts.length ? pts[pts.length - 1].s : 0;
    $("#readout").textContent = `At hour ${tCut.toFixed(1)}: ${seen.length} shadowed requests graded; only the candidate failed on ${b}, only the incumbent on ${c}; CUSUM ${s.toFixed(2)} of ${R.h.toFixed(2)}.`;
  }

  function renderTimeline() {
    if (!RUNS.length) { $("#timeline-chart").innerHTML = `<p class="notice">No shadow run in data/.</p>`; return; }
    $("#run-seg").innerHTML = RUNS.map((r, i) => `<button type="button" data-run="${i}" aria-pressed="${i === 0}">${esc(r.name)}</button>`).join("");
    const head = () => {
      const R = RUNS[+tl.run];
      const delay = R.alarm != null ? R.alarm - R.onset : null;
      const n = R.alarm != null ? R.requests.filter((r) => r.t >= R.onset && r.t <= R.alarm).length : null;
      $("#tl-head").innerHTML = `<span>${esc(R.desc)}</span><span><b>${R.requests.length}</b> shadowed requests shown</span>${R.alarm != null ? `<span class="alarm">alarm ${f1(delay)} h after ${R.onset > 0 ? "the regression started" : "the start"}, after ${n} shadowed requests</span>` : "<span>no alarm</span>"}`;
      $("#scrub").value = 1000;
      drawTimeline(null);
    };
    seg("#run-seg", "run", tl, head);
    $("#scrub").addEventListener("input", (e) => drawTimeline((+e.target.value / 1000) * RUNS[+tl.run].horizon));
    head();
  }

  /* ------------------------------------------------------------ Project 10 tables */
  function renderDetect(S) {
    const dets = ["cusum", "sprt", "nightly_day", "nightly_cumulative"];
    const rows = S.sweep.map((r) => `<tr><td>${r.delta === 0 ? "none (A/A)" : pp(-r.delta, 1)}</td>${dets.map((d) => {
      const x = r[d];
      return r.delta === 0 ? `<td class="r">false alarm ${pct(x.false_alarm, 1)}${ci(x.false_alarm_ci, (v) => pct(v, 1))}</td>` : `<td class="r">${pct(x.detect_within_1d)}${ci(x.detect_within_1d_ci)}<span class="ci">median ${f1(x.median_delay_h)} h</span></td>`;
    }).join("")}</tr>`);
    const ds = S.detector_settings;
    let h = `<p>Each row injects a regression of the given size into the candidate during the second replayed day, at a uniformly random time, and replays a 7-day window ${S.replays_per_scenario} times from a random start day. The cell is the share of replays with an alarm within 24 hours of the onset, its 95% Wilson interval and the median delay to the alarm. The first row has no regression, so every alarm is false. CUSUM and SPRT use p1 = ${ds.p1.toFixed(3)} (a ${Math.round(ds.design_delta * 100)}-point regression at the measured discordance of ${pct(S.null_discordance, 1)}); the CUSUM threshold h = ${ds.h.toFixed(2)} gives at most ${pct(ds.false_alarm_target_per_7_days)} false alarms per 7 days under a fair coin. Nightly tests run a one-sided McNemar test at the 5% level at the end of each day, without correction.</p>`;
    h += `<div class="dense">${tfig(["Injected regression"].concat(dets.map((d) => ({ t: DET_LABEL[d], r: 1 }))), rows, `Incumbent: ${esc(label(S.incumbent))}, ${Math.round(S.stream.shadowed_per_day)} shadowed requests per day on average.`)}</div>`;
    const sm = S.smallest_detectable_within_1d;
    h += `<p>Smallest regression detected within a day in at least 80% of replays: ${dets.map((d) => `${DET_LABEL[d]}: ${sm[d] == null ? "none up to 30 points" : `${Math.round(sm[d] * 100)} points`}`).join("; ")}.</p>`;
    const rc = S.real_candidates.map((r) => `<tr><td>${esc(label(r.candidate))}</td><td class="r">${r.offline_delta_vs_incumbent == null ? "n/a" : pp(r.offline_delta_vs_incumbent)}${r.offline_ci ? ci(r.offline_ci, pp) : ""}</td><td class="r">${pct(r.alarm_within_7d)}</td></tr>`);
    h += tfig(["Candidate shadowed from the start", { t: "Offline accuracy minus incumbent", r: 1 }, { t: "CUSUM alarm within 7 days", r: 1 }], rc, "Real candidates: the other recorded configurations, shadowed against the incumbent from the first request.");
    $("#detect-out").innerHTML = h;
  }

  function renderVolume(S) {
    const ds = [0.01, 0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.2];
    const rows = S.volume.map((v) => `<tr><td>${v.volume}x (${Math.round(v.shadowed_per_day)} per day)</td><td class="r">${(() => { const z = v.by_delta.find((x) => x.delta === 0); return z ? pct(z.false_alarm, 1) : ""; })()}</td>${ds.map((d) => { const r = v.by_delta.find((x) => Math.abs(x.delta - d) < 1e-9); return `<td class="r">${r ? pct(r.detect_within_1d) : ""}</td>`; }).join("")}<td class="r">${v.smallest_detectable_within_1d == null ? "> 20" : Math.round(v.smallest_detectable_within_1d * 100)}</td></tr>`);
    let h = `<div class="dense">` + tfig(["Traffic", { t: "A/A false alarm", r: 1 }].concat(ds.map((d) => ({ t: `${d * 100} pts`, r: 1 }))).concat([{ t: "Smallest, pts", r: 1 }]), rows, "CUSUM detection within 24 hours of onset at multiples of the log's volume (the log replayed several times over, superposed), threshold recalibrated per volume.") + `</div>`;
    const ge = [];
    S.grader_error.forEach((g) => {
      [["by_delta", "clean-grader calibration"], ["by_delta_recalibrated", "recalibrated"]].forEach(([k, lab]) => {
        if (g.grader_error === 0 && k === "by_delta_recalibrated") return;
        ge.push(`<tr><td>${pct(g.grader_error)}</td><td>${g.grader_error ? lab : ""}</td><td class="r">${pct(g.noisy_discordance, 1)}</td>${g[k].map((r) => `<td class="r">${r.delta === 0 ? pct(r.false_alarm, 1) : pct(r.detect_within_1d)}</td>`).join("")}</tr>`);
      });
    });
    h += `<div class="dense">` + tfig(["Grade flipped", "CUSUM settings", { t: "A/A discordance", r: 1 }, { t: "False alarm, no regression", r: 1 }, { t: "10-pt regression, within 1 day", r: 1 }, { t: "20-pt regression, within 1 day", r: 1 }], ge, "Each grade flipped at random with the given probability, as a stand-in for a grader without ground truth. Clean-grader calibration keeps p1 and h from the noiseless grader; recalibrated sets them for the discordance the noisy grader produces.") + `</div>`;
    $("#volume-out").innerHTML = h;
  }

  function renderSpend(SP) {
    if (!SP) return;
    const rows = Object.entries(SP.components).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="r">${v.episodes || ""}</td><td class="r">${usd(v.usd, 3)}</td></tr>`);
    rows.push(`<tr class="hl"><td>Total Bedrock</td><td class="r"></td><td class="r">${usd(SP.total_bedrock_usd, 2)}</td></tr>`);
    $("#spend-out").innerHTML = tfig(["Component", { t: "Episode records", r: 1 }, { t: "USD", r: 1 }], rows, `Computed from Bedrock token counts and list prices. ${esc(SP.note)} Cap ${usd(SP.cap_bedrock_usd, 0)}. Hugging Face Jobs: ${usd(SP.hf_jobs_usd, 2)}.`);
  }

  function renderAbstract(S, AC) {
    const sel = P.configs.find((c) => c.config === P.selected);
    const best = P.configs.find((c) => c.config === P.best_config);
    const r = P.rules[0];
    let h = `<p>Selected under the rule "${esc(r.rule)}": <span class="n">${esc(label(P.selected))}</span>, accuracy ${pct(sel.accuracy, 1)} (${pct(sel.accuracy_ci[0], 1)} to ${pct(sel.accuracy_ci[1], 1)}) at ${usd(sel.cost_per_task, 5)} per task, against ${pct(best.accuracy, 1)} at ${usd(best.cost_per_task, 5)} for the most accurate configuration. The rule picks it in ${pct(r.selection_share[P.selected])} of bootstrap replicates with all runs, and ${pct(r.selection_share_single_run[P.selected])} with one run per task.</p>`;
    if (S) {
      const sm = S.smallest_detectable_within_1d.cusum;
      h += `<p>Shadow evaluation at ${Math.round(S.stream.shadowed_per_day)} shadowed requests per day: the CUSUM detects ${sm == null ? "no tested regression" : `a regression of ${Math.round(sm * 100)} points or more`} within a day in at least 80% of replays, with ${pct(S.sweep[0].cusum.false_alarm, 1)} false alarms per 7-day run when there is no regression${AC ? `, if the incumbent disagrees with itself as rarely as its recorded runs did (${pct(AC.recorded_discordance, 1)}). In a live A/A control it disagreed on ${pct(AC.live_discordance, 1)} of pairs, at which the same threshold gives ${pct(AC.false_alarm_per_7d_calibrated_cusum.live, 1)} false alarms per 7 days` : ""}.</p>`;
    }
    $("#abstract-results").innerHTML = h;
    $("#meta").innerHTML = `<span>WorkBench, ${P.tasks} tasks</span><span>${P.configs.length} configurations</span><span>Amazon Bedrock, us-west-2</span>${S ? `<span>WildChat-1M timestamps, ${S.stream.requests_per_day} requests per day</span>` : ""}`;
  }

  let rt = null;
  addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (P) drawPareto(); if (RUNS.length) drawTimeline(null); }, 150); });

  const get = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all([get("data/pareto.json"), get("data/shadow.json"), get("data/live_shadow.json"), get("data/live_shadow_aa.json"), get("data/spend.json"), get("data/live_aa_check.json")]).then(([p, s, l, la, sp, ac]) => {
    if (!p) { $("#abstract-results").innerHTML = `<p class="notice">Could not load data/pareto.json. Run <code>make report</code> and serve the ui/ folder over HTTP, for example with the FastAPI app.</p>`; return; }
    P = p;
    renderPareto();
    renderConfigs();
    renderErrors();
    renderAbstract(s, ac);
    if (s) {
      RUNS = runsFrom(s, l, la);
      renderTimeline();
      renderDetect(s);
      renderVolume(s);
    }
    renderSpend(sp);
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  });
})();
