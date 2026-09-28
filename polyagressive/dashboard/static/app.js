"use strict";
// Dashboard do Poly-Agressive. Sem framework e sem CDN: funciona offline e não depende de nada externo.

const TOKEN = document.querySelector('meta[name="pa-token"]').content;
const TZ = "America/Sao_Paulo";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

async function api(path, body) {
  const opts = { headers: { "X-PA-Token": TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || data.error) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

// ------------------------------------------------------------------ formatação
const USD = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "USD" });
const usd = (x, sign = false) => (x == null ? "–" : (sign && x > 0 ? "+" : "") + USD.format(x));
const pct = (x, d = 1, sign = false) => (x == null ? "–" : (sign && x > 0 ? "+" : "") + (x * 100).toFixed(d).replace(".", ",") + "%");
const cents = (p) => (p == null ? "–" : (p * 100).toFixed(1).replace(".", ",") + "¢");
const num = (x, d = 2) => (x == null ? "–" : Number(x).toLocaleString("pt-BR", { maximumFractionDigits: d }));
const tone = (x) => (x == null ? "" : x > 0.0000001 ? "good" : x < -0.0000001 ? "bad" : "");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const side = (s) => (s === "yes" ? "Sim" : s === "no" ? "Não" : esc(s));

function when(iso, withDate = true) {
  if (!iso) return "–";
  const d = new Date(iso);
  const o = { timeZone: TZ, hour: "2-digit", minute: "2-digit" };
  if (withDate) Object.assign(o, { day: "2-digit", month: "2-digit" });
  return d.toLocaleString("pt-BR", o);
}
function rel(iso) {
  if (!iso) return "";
  const s = Math.round((new Date(iso) - Date.now()) / 1000);
  const a = Math.abs(s);
  const t = a < 60 ? `${a}s` : a < 3600 ? `${Math.round(a / 60)} min` : a < 86400 ? `${(a / 3600).toFixed(1).replace(".", ",")} h` : `${Math.round(a / 86400)} d`;
  return s >= 0 ? `em ${t}` : `há ${t}`;
}
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (err ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), err ? 9000 : 5000);
}
async function act(fn, okMsg) {
  try {
    const r = await fn();
    toast(r?.message || okMsg || "Feito.");
    return r;
  } catch (e) {
    toast(e.message, true);
  }
}
// Confirmação sem diálogo do navegador: o primeiro clique arma, o segundo confirma.
function confirmInline(btn) {
  if (btn.dataset.armed) return true;
  btn.dataset.armed = "1";
  const old = btn.textContent;
  btn.textContent = "Confirmar?";
  setTimeout(() => { delete btn.dataset.armed; btn.textContent = old; }, 3500);
  return false;
}

// ------------------------------------------------------------------ markdown (escapa tudo antes; notas vêm da web)
function inline(s) {
  s = esc(s);
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = s.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => `<a href="#" class="wikilink" data-note="${target}">${alias || target.split("/").pop()}</a>`);
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>");
  s = s.replace(/\u0000(\d+)\u0000/g, (_, n) => `<code>${codes[+n]}</code>`);
  return s;
}
function renderList(items) {
  let html = "";
  const stack = [];
  for (const it of items) {
    while (stack.length && it.indent < stack[stack.length - 1].indent) html += `</li></${stack.pop().tag}>`;
    const top = stack[stack.length - 1];
    if (!top || it.indent > top.indent) {
      const tag = it.ordered ? "ol" : "ul";
      stack.push({ indent: it.indent, tag });
      html += `<${tag}><li>${inline(it.text)}`;
    } else {
      html += `</li><li>${inline(it.text)}`;
    }
  }
  while (stack.length) html += `</li></${stack.pop().tag}>`;
  return html;
}
function md(text) {
  let lines = String(text || "").replace(/\r/g, "").split("\n");
  const out = [];
  if (lines[0] === "---") {
    const end = lines.indexOf("---", 1);
    if (end > 0) {
      const rows = lines.slice(1, end).filter((l) => l.includes(":")).map((l) => {
        const k = l.slice(0, l.indexOf(":")), v = l.slice(l.indexOf(":") + 1).trim();
        return `<tr><td class="muted">${esc(k)}</td><td>${inline(v.replace(/^"|"$/g, ""))}</td></tr>`;
      });
      if (rows.length) out.push(`<table class="frontmatter">${rows.join("")}</table>`);
      lines = lines.slice(end + 1);
    }
  }
  const isBlock = (l) => /^(#{1,6}\s|```|>|\s*([-*+]|\d+\.)\s+|\s*\|)/.test(l) || /^\s*(-{3,}|\*{3,})\s*$/.test(l);
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`);
    } else if (/^#{1,6}\s/.test(line)) {
      const n = line.match(/^#+/)[0].length;
      out.push(`<h${n}>${inline(line.slice(n).trim())}</h${n}>`);
      i++;
    } else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      out.push("<hr>");
      i++;
    } else if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || "")) {
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(rows[0]).map((c) => `<th>${inline(c)}</th>`).join("");
      const body = rows.slice(2).map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("");
      out.push(`<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`);
    } else if (/^>/.test(line)) {
      const buf = [];
      while (i < lines.length && /^>/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
      const m = (buf[0] || "").match(/^\[!(\w+)\]\s*(.*)$/);
      if (m) {
        buf.shift();
        out.push(`<blockquote class="callout-${esc(m[1].toLowerCase())}"><div class="callout-title">${inline(m[2] || m[1])}</div>${md(buf.join("\n"))}</blockquote>`);
      } else {
        out.push(`<blockquote>${md(buf.join("\n"))}</blockquote>`);
      }
    } else if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[i])) {
        const m = lines[i].match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/);
        items.push({ indent: m[1].replace(/\t/g, "  ").length, ordered: /\d/.test(m[2]), text: m[3] });
        i++;
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*+]|\d+\.)\s+/.test(lines[i])) items[items.length - 1].text += " " + lines[i++].trim();
      }
      out.push(renderList(items));
    } else if (!line.trim()) {
      i++;
    } else {
      const buf = [];
      while (i < lines.length && lines[i].trim() && !isBlock(lines[i])) buf.push(lines[i++]);
      if (!buf.length) buf.push(lines[i++]);
      out.push(`<p>${inline(buf.join(" "))}</p>`);
    }
  }
  return out.join("\n");
}

// ------------------------------------------------------------------ gráfico de patrimônio (SVG)
function renderChart(el, points, baseline) {
  if (points.length < 2) {
    el.innerHTML = '<div class="empty">O gráfico aparece depois de alguns heartbeats.</div>';
    return;
  }
  const W = el.clientWidth || 900, H = el.clientHeight || 260;
  const P = { l: 72, r: 14, t: 12, b: 26 };
  const xs = points.map((p) => p.t), ys = points.map((p) => p.v);
  let y0 = Math.min(...ys, baseline ?? Infinity), y1 = Math.max(...ys, baseline ?? -Infinity);
  if (y1 - y0 < 1) { y0 -= 0.5; y1 += 0.5; }
  const py = (y1 - y0) * 0.1; y0 -= py; y1 += py;
  const x0 = xs[0], x1 = xs[xs.length - 1];
  const X = (t) => P.l + ((t - x0) / Math.max(1, x1 - x0)) * (W - P.l - P.r);
  const Y = (v) => P.t + (1 - (v - y0) / (y1 - y0)) * (H - P.t - P.b);
  const line = points.map((p, k) => `${k ? "L" : "M"}${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
  const area = `${line}L${X(x1).toFixed(1)},${H - P.b}L${X(x0).toFixed(1)},${H - P.b}Z`;
  const up = ys[ys.length - 1] >= (baseline ?? ys[0]);
  const color = up ? "var(--good)" : "var(--bad)";
  let grid = "";
  for (let k = 0; k <= 4; k++) {
    const v = y0 + ((y1 - y0) * k) / 4, y = Y(v).toFixed(1);
    grid += `<line x1="${P.l}" x2="${W - P.r}" y1="${y}" y2="${y}" style="stroke:var(--line)" stroke-dasharray="3 4"/>`;
    grid += `<text x="${P.l - 8}" y="${+y + 4}" text-anchor="end" style="fill:var(--muted);font-size:11px">${esc(usd(v))}</text>`;
  }
  const base = baseline != null ? `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(baseline)}" y2="${Y(baseline)}" style="stroke:var(--muted)" stroke-width="1"/>` : "";
  const labels = [x0, x1].map((t, k) => `<text x="${k ? W - P.r : P.l}" y="${H - 6}" text-anchor="${k ? "end" : "start"}" style="fill:var(--muted);font-size:11px">${esc(when(new Date(t).toISOString()))}</text>`).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="eqg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" style="stop-color:${color}" stop-opacity=".28"/><stop offset="1" style="stop-color:${color}" stop-opacity="0"/></linearGradient></defs>
    ${grid}${base}<path d="${area}" fill="url(#eqg)"/><path d="${line}" fill="none" style="stroke:${color}" stroke-width="2"/>
    <line id="eq-cursor" y1="${P.t}" y2="${H - P.b}" style="stroke:var(--muted)" stroke-width="1" visibility="hidden"/>${labels}</svg><div class="tip hidden"></div>`;
  const tip = $(".tip", el), cursor = $("#eq-cursor", el);
  el.onmousemove = (e) => {
    const rect = el.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * W;
    let best = 0;
    for (let k = 1; k < points.length; k++) if (Math.abs(X(points[k].t) - x) < Math.abs(X(points[best].t) - x)) best = k;
    const p = points[best];
    cursor.setAttribute("x1", X(p.t)); cursor.setAttribute("x2", X(p.t)); cursor.setAttribute("visibility", "visible");
    tip.classList.remove("hidden");
    tip.style.left = `${(X(p.t) / W) * rect.width}px`;
    tip.style.top = `${(Y(p.v) / H) * rect.height}px`;
    tip.innerHTML = `<b>${esc(usd(p.v))}</b> <span class="muted">heartbeat ${p.hb ?? "?"} · ${esc(when(new Date(p.t).toISOString()))}</span>`;
  };
  el.onmouseleave = () => { tip.classList.add("hidden"); cursor.setAttribute("visibility", "hidden"); };
}

// ------------------------------------------------------------------ topo e visão geral
let OV = null, SCHED = null, HIST = [];

function statusOf(ov) {
  if (!ov) return { cls: "", text: "carregando…", sub: "" };
  if (ov.running) return { cls: "run", text: "Heartbeat em andamento", sub: `desde ${when(ov.running_since, false)}` };
  if (ov.paused) return { cls: "paused", text: "Pausado", sub: ov.pause_reason || "" };
  const hb = SCHED?.heartbeat;
  if (SCHED && (!hb || hb.error)) return { cls: "err", text: "Agendador desligado", sub: "instale em Visão geral → Agendador" };
  if (hb && hb.here === false) return { cls: "err", text: "Agendador em outro clone", sub: hb.Dir || "" };
  const overdue = ov.next_heartbeat && new Date(ov.next_heartbeat) <= Date.now();
  return { cls: "ok", text: "Rodando", sub: !ov.next_heartbeat ? "aguardando o primeiro heartbeat" : overdue ? "heartbeat vencido: roda no próximo minuto" : `próximo heartbeat ${rel(ov.next_heartbeat)}` };
}

function renderHeader() {
  const st = statusOf(OV);
  const pill = $("#status-pill");
  pill.className = "pill " + st.cls;
  pill.textContent = st.text;
  $("#status-sub").textContent = st.sub;
  if (!OV) return;
  $("#mode-badge").textContent = String(OV.mode || "paper").toUpperCase();
  $("#clone-label").textContent = `clone ${OV.clone}`;
  $("#btn-pause").textContent = OV.paused ? "Retomar" : "Pausar";
  $("#btn-pause").classList.toggle("primary", OV.paused);
  $("#btn-hb").disabled = !!OV.running;
}

function kpi(label, value, sub = "", cls = "") {
  return `<div class="kpi"><div class="label">${esc(label)}</div><div class="value ${cls}">${value}</div><div class="sub muted">${sub}</div></div>`;
}

function renderOverview() {
  const s = OV.summary;
  $("#kpis").innerHTML = [
    kpi("Patrimônio", esc(usd(s.equity)), `<span class="${tone(s.roi)}">${esc(pct(s.roi, 2, true))}</span> sobre ${esc(usd(s.deposits))}`),
    kpi("Stake fixa", esc(usd(s.stake)), `${esc(pct(s.stake_pct, 1))} do patrimônio por entrada`),
    kpi("Caixa livre", esc(usd(s.free_cash)), `reservado em ordens ${esc(usd(s.reserved))}`),
    kpi("Em posições", esc(usd(s.positions_value)), `${s.open_positions} abertas · ${s.open_orders} ordens`),
    kpi("PnL realizado", esc(usd(s.realized, true)), `${s.closed_trades} encerradas`, tone(s.realized)),
    kpi("PnL não realizado", esc(usd(s.unrealized, true)), `pico ${esc(usd(s.peak))}`, tone(s.unrealized)),
  ].join("");

  const br = $("#card-breaker");
  br.classList.toggle("hidden", !OV.breaker);
  if (OV.breaker) {
    br.innerHTML = `<div class="card-head"><h2 class="warn">Disjuntor ligado</h2><button class="btn small" id="breaker-reset">Rearmar (decisão minha)</button></div><div>${esc(OV.breaker)}</div>`;
    $("#breaker-reset").onclick = (e) => { if (confirmInline(e.target)) act(() => api("/api/breaker/reset", {})).then(refresh); };
  }

  const t = OV.last_heartbeat || {};
  $("#card-hb").innerHTML = `
    <div class="card-head"><h2>Heartbeat</h2><span class="muted small">${t.heartbeat ? "#" + t.heartbeat : ""}</span></div>
    <dl class="facts">
      <dt>Último</dt><dd>${esc(when(OV.last_heartbeat_start))} <span class="muted">(${esc(rel(OV.last_heartbeat_start))}, ${num(t.seconds, 0)} s)</span></dd>
      <dt>Próximo</dt><dd>${OV.paused ? '<span class="warn">pausado</span>' : !OV.next_heartbeat ? "–" : new Date(OV.next_heartbeat) <= Date.now() ? `<span class="warn">vencido desde ${esc(when(OV.next_heartbeat, false))}</span>` : esc(when(OV.next_heartbeat)) + ` <span class="muted">${esc(rel(OV.next_heartbeat))}</span>`}</dd>
      <dt>Motor</dt><dd>${t.settlements ?? 0} liquidações · ${t.orders ?? 0} eventos de ordem · ${t.exits ?? 0} saídas · fila ${t.queue ?? 0}</dd>
      <dt>Ações</dt><dd>${(t.actions || []).length ? esc((t.actions || []).join(" · ")) : '<span class="muted">nenhuma do agente</span>'}</dd>
      ${t.pr ? `<dt>PR</dt><dd><a href="${esc(t.pr)}" target="_blank" rel="noopener">${esc(t.pr.split("/").pop())}</a></dd>` : ""}
      ${t.error ? `<dt>Erro</dt><dd class="bad">${esc(t.error)}</dd>` : ""}
    </dl>
    <div class="row" style="margin-top:12px">
      <span class="muted small">Intervalo</span>
      <input id="quick-interval" class="input small" type="number" min="5" max="1440" step="1" value="${OV.heartbeat_minutes}" style="width:80px">
      <span class="muted small">min</span>
      <button class="btn small" id="quick-interval-save">Salvar</button>
    </div>`;
  $("#quick-interval-save").onclick = () => saveConfig({ "schedule.heartbeat_minutes": Number($("#quick-interval").value) });

  const a = OV.agent, last = a.last || {};
  const cadence = a.every_n_heartbeats > 1 ? `a cada ${a.every_n_heartbeats} heartbeats` : "todo heartbeat";
  $("#card-agent").innerHTML = `
    <div class="card-head"><h2>Agente Claude</h2><span class="${a.enabled ? "good" : "warn"} small">${a.enabled ? "ligado" : "desligado"}</span></div>
    <dl class="facts">
      <dt>Modelo</dt><dd><b>${esc(a.model)}</b> · effort <b>${esc(a.effort)}</b></dd>
      <dt>Cadência</dt><dd>${esc(cadence)} · janela ${esc(a.active_hours)}</dd>
      <dt>Hoje</dt><dd>${a.runs_today} de ${a.max_runs_per_day} execuções</dd>
      ${a.backoff_until ? `<dt>Espera</dt><dd class="warn">cota esgotada até ${esc(when(a.backoff_until))} <button class="btn small" id="clear-backoff">zerar</button></dd>` : ""}
      <dt>Última</dt><dd>${last.at ? `${esc(when(last.at))} · <span class="${last.ok ? "good" : "bad"}">${last.ok ? "ok" : "falhou"}</span> · ${num(last.seconds, 0)} s · ${last.turns ?? "–"} turnos` : "–"}</dd>
    </dl>
    ${last.summary || last.error ? `<div class="md small" style="margin-top:10px">${md((last.ok ? last.summary : last.error || "").split("\n").slice(0, 7).join("\n"))}</div>` : ""}`;
  const cb = $("#clear-backoff");
  if (cb) cb.onclick = () => act(() => api("/api/agent/clear-backoff", {})).then(refresh);

  const alerts = [...(t.alerts || [])];
  if (OV.errors.git) alerts.push("git: " + OV.errors.git);
  if (OV.errors.ship) alerts.push("ship: " + OV.errors.ship);
  const ds = OV.dashboard_ship;
  if (ds.pending) alerts.push(`${ds.pending} PR(s) de configuração na fila (esperando o heartbeat liberar o git)`);
  if (ds.last && !ds.last.ok) alerts.push("PR de configuração falhou: " + ds.last.error);
  const box = $("#card-alerts");
  box.classList.toggle("hidden", !alerts.length);
  box.innerHTML = `<div class="card-head"><h2>Avisos</h2></div><ul>${alerts.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
}

function renderScheduler() {
  const box = $("#card-scheduler");
  if (!SCHED) { box.innerHTML = '<div class="card-head"><h2>Agendador do Windows</h2></div><div class="muted">consultando…</div>'; return; }
  const row = (label, target, info) => {
    const ok = info && !info.error;
    const lastRun = ok && info.LastRun && !info.LastRun.startsWith("1999") ? when(info.LastRun) : "nunca";
    return `<div style="margin-bottom:12px">
      <div class="row" style="justify-content:space-between"><b>${label}</b>
        <span class="${ok ? (info.here === false ? "bad" : "good") : "warn"} small">${ok ? esc(info.State) + (info.here === false ? " · outro clone" : "") : "não instalado"}</span></div>
      ${ok ? `<div class="muted small">último disparo ${esc(lastRun)} (código ${esc(info.LastResult)})${info.here === false ? `<br>aponta para ${esc(info.Dir)}` : ""}</div>` : ""}
      <div class="row" style="margin-top:6px">
        ${ok ? `<button class="btn small" data-sched="run" data-target="${target}">Disparar</button><button class="btn small danger" data-sched="remove" data-target="${target}">Remover</button>`
             : `<button class="btn small primary" data-sched="install" data-target="${target}">Instalar</button>`}
      </div></div>`;
  };
  box.innerHTML = `<div class="card-head"><h2>Agendador do Windows</h2></div>
    ${row("Heartbeat (acorda a cada minuto)", "heartbeat", SCHED.heartbeat)}
    ${row("Dashboard no logon", "dashboard", SCHED.dashboard)}`;
  $$("[data-sched]", box).forEach((b) => {
    b.onclick = () => {
      if (b.dataset.sched === "remove" && !confirmInline(b)) return;
      act(() => api("/api/schedule", { action: b.dataset.sched, target: b.dataset.target })).then(loadScheduler);
    };
  });
}

async function loadOverview() {
  OV = await api("/api/overview");
  renderHeader();
  renderOverview();
}
async function loadScheduler() {
  try { SCHED = await api("/api/scheduler"); } catch (e) { SCHED = { heartbeat: { error: e.message }, dashboard: null }; }
  renderScheduler();
  renderHeader();
}
async function loadHistory() {
  const h = await api("/api/history?limit=3000");
  HIST = h.heartbeats || [];
  const pts = HIST.filter((t) => t.equity != null).map((t) => ({ t: new Date(t.start).getTime(), v: t.equity, hb: t.heartbeat }));
  renderChart($("#equity-chart"), pts, OV?.summary?.deposits ?? 100);
  $("#chart-note").textContent = pts.length ? `${pts.length} heartbeats registrados` : "";
}

// ------------------------------------------------------------------ posições (encerradas no formato da tabela que eu uso)
async function loadPositions() {
  const d = await api("/api/positions");
  $("#pos-count").textContent = `${d.open.length} abertas`;
  $("#pos-open").innerHTML = d.open.length ? `<table><thead><tr>
      <th>Mercado</th><th>Lado</th><th class="num">Contratos</th><th class="num">Custo médio</th><th class="num">Bid / Ask</th>
      <th class="num">Valor</th><th class="num">PnL</th><th class="num">Prob agente → usada</th><th>Estratégia</th><th class="num">Resolve</th></tr></thead><tbody>
      ${d.open.map((p) => `<tr>
        <td>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.question)}</a>` : esc(p.question)}${p.thesis ? `<div class="sub">${esc(p.thesis.slice(0, 240))}</div>` : ""}</td>
        <td>${side(p.side)}</td><td class="num">${num(p.shares)}</td><td class="num">${cents(p.avg_cost)}</td>
        <td class="num">${cents(p.bid)} / ${cents(p.ask)}</td><td class="num">${usd(p.value)}</td>
        <td class="num ${tone(p.pnl)}">${usd(p.pnl, true)}</td><td class="num">${p.prob_raw != null ? pct(p.prob_raw, 0) : "–"} → ${p.prob_used != null ? pct(p.prob_used, 0) : "–"}</td>
        <td>${esc(p.strategy)}</td><td class="num">${p.hours_left != null ? (p.hours_left > 48 ? num(p.hours_left / 24, 1) + " d" : num(p.hours_left, 0) + " h") : "–"}</td></tr>`).join("")}
      </tbody></table>` : '<div class="empty">Sem posições abertas.</div>';
  const wins = d.closed.filter((t) => t.pnl > 0).length, pnl = d.closed.reduce((a, t) => a + (t.pnl || 0), 0);
  $("#closed-summary").textContent = d.closed.length ? `${d.closed.length} encerradas · ${wins} ganhas · PnL ${usd(pnl, true)}` : "";
  $("#pos-closed").innerHTML = d.closed.length ? `<table><thead><tr><th>Encerrada</th><th>Mercado</th><th>Lado</th><th>Como</th>
      <th class="num">Entrada → saída</th><th class="num">Investido</th><th class="num">PnL</th><th class="num">ROI</th><th>Estratégia</th></tr></thead><tbody>
      ${d.closed.map((t) => `<tr><td>${esc(when(t.closed_at))}</td><td>${esc(t.question)}</td><td>${side(t.side)}</td>
        <td>${t.how === "settle" ? "liquidação" : "venda"}</td><td class="num">${cents(t.entry_price)} → ${cents(t.exit_price)}</td>
        <td class="num">${usd(t.invested)}</td><td class="num ${tone(t.pnl)}">${usd(t.pnl, true)}</td>
        <td class="num ${tone(t.roi)}">${pct(t.roi, 1, true)}</td><td>${esc(t.strategy)}</td></tr>`).join("")}
      </tbody></table>` : '<div class="empty">Nenhuma operação encerrada ainda.</div>';
}

// ------------------------------------------------------------------ ordens
async function loadOrders() {
  const d = await api("/api/orders");
  $("#orders-open").innerHTML = d.open.length ? `<table><thead><tr><th>id</th><th>Mercado</th><th>Lado</th><th class="num">Limite</th>
      <th class="num">Preenchido</th><th class="num">Fila inicial</th><th class="num">Reservado</th><th>Expira</th><th>Estratégia</th><th></th></tr></thead><tbody>
      ${d.open.map((o) => `<tr><td><code>${esc(o.order_id)}</code></td><td>${esc(o.question)}${o.thesis ? `<div class="sub">${esc(o.thesis.slice(0, 200))}</div>` : ""}</td>
        <td>${side(o.side)}</td><td class="num">${cents(o.limit)}</td><td class="num">${num(o.filled)}/${num(o.shares)}</td>
        <td class="num">${num(o.queue_ahead)}</td><td class="num">${usd(o.reserve)}</td><td>${esc(when(o.expires))}</td><td>${esc(o.strategy)}</td>
        <td><button class="btn small danger" data-cancel="${esc(o.order_id)}">Cancelar</button></td></tr>`).join("")}
      </tbody></table>` : '<div class="empty">Nenhuma ordem pendente.</div>';
  $$("[data-cancel]").forEach((b) => (b.onclick = () => { if (confirmInline(b)) act(() => api("/api/order/cancel", { order_id: b.dataset.cancel })).then(loadOrders); }));
  $("#orders-log").innerHTML = d.log.length ? `<table><thead><tr><th>Quando</th><th>id</th><th>Status</th><th>Mercado</th><th>Lado</th><th class="num">Limite</th><th>Motivo</th></tr></thead><tbody>
      ${d.log.map((e) => `<tr><td>${esc(when(e.ts))}</td><td><code>${esc(e.order_id)}</code></td><td>${esc(e.status || e.action)}</td>
        <td>${esc(e.question || e.ticker || "")}</td><td>${side(e.side_outcome)}</td><td class="num">${cents(e.limit)}</td><td class="small">${esc(e.reason || "")}</td></tr>`).join("")}
      </tbody></table>` : '<div class="empty">Sem histórico.</div>';
}

// ------------------------------------------------------------------ radar
async function loadRadar() {
  const d = await api("/api/radar");
  $("#radar-at").textContent = d.at ? `heartbeat ${d.heartbeat} · ${when(d.at)} (${rel(d.at)})` : "";
  $("#radar-scanners").innerHTML = (d.scanners || []).map((s) => `<b>${esc(s.name)}</b> ${s.candidates} candidatos ${s.errors?.length ? `<span class="warn">(${s.errors.length} erro)</span>` : ""}`).join(" · ");
  $("#radar-queue").innerHTML = d.queue?.length ? `<table><thead><tr><th>#</th><th>Mercado</th><th>Lado</th><th class="num">Preço</th><th class="num">Se acertar</th>
      <th class="num">Referência</th><th>Estratégia</th><th class="num">Resolve</th></tr></thead><tbody>
      ${d.queue.map((c, i) => `<tr><td>${i + 1}</td><td><a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.label)}</a>
        ${c.evidence === "hard" ? '<span class="tag hard">prova dura</span>' : ""}${c.maker ? '<span class="tag maker">maker</span>' : ""}
        <div class="reason">${esc(c.reason)}</div><div class="sub"><code>${esc(c.ticker)}</code></div></td>
        <td>${side(c.side)}</td><td class="num big">${cents(c.price)}</td><td class="num good">${pct(c.roi_win, 0)}</td>
        <td class="num">${c.ref_prob != null ? pct(c.ref_prob, 0) : "–"}</td><td>${esc(c.strategy)} · ${esc(c.category)}</td>
        <td class="num">${esc(rel(c.resolves_at))}</td></tr>`).join("")}</tbody></table>` : '<div class="empty">O radar aparece depois do primeiro heartbeat.</div>';
}

// ------------------------------------------------------------------ estratégias
function perfTable(rows, label) {
  if (!rows.length) return '<div class="empty">Ainda sem operações.</div>';
  return `<table><thead><tr><th>${label}</th><th class="num">Encerradas</th><th class="num">Acerto</th><th class="num">Acerto implícito</th>
    <th class="num">PnL</th><th class="num">ROI</th><th class="num">Múltiplo dos acertos</th><th class="num">Brier meu / mercado</th>
    <th class="num">CLV</th><th class="num">Abertas</th><th>Pronta p/ real</th></tr></thead><tbody>
    ${rows.map((r) => `<tr><td><b>${esc(r.name)}</b></td><td class="num">${r.closed}</td><td class="num">${r.hit_rate != null ? pct(r.hit_rate, 0) : "–"}</td>
      <td class="num">${r.implied_hit != null ? pct(r.implied_hit, 0) : "–"}</td><td class="num ${tone(r.pnl)}">${usd(r.pnl, true)}</td>
      <td class="num ${tone(r.roi)}">${r.roi != null ? pct(r.roi, 1, true) : "–"}</td><td class="num">${r.win_multiple != null ? num(r.win_multiple, 1) + "x" : "–"}</td>
      <td class="num">${r.brier_model != null ? r.brier_model.toFixed(3) : "–"} / ${r.brier_market != null ? r.brier_market.toFixed(3) : "–"}</td>
      <td class="num ${tone(r.clv)}">${r.clv != null ? (r.clv * 100).toFixed(1).replace(".", ",") + "¢" : "–"}</td><td class="num">${r.open}</td>
      <td>${r.ready ? '<span class="good">sim</span>' : '<span class="muted">não</span>'}</td></tr>`).join("")}</tbody></table>`;
}
function sw(path, checked, disabled = false) {
  return `<label class="switch"><input type="checkbox" data-path="${esc(path)}" ${checked ? "checked" : ""} ${disabled ? "disabled" : ""}><span></span></label>`;
}
async function loadStrategies() {
  const d = await api("/api/performance");
  $("#perf-strategy").innerHTML = perfTable(d.by_strategy, "Estratégia");
  $("#perf-category").innerHTML = perfTable(d.by_category, "Categoria");
  $("#perf-criteria").textContent = `Critério para dinheiro real: ≥ ${d.criteria.min_closed} encerradas, ROI > 0, Brier meu < Brier do mercado, CLV > 0 — e só em categoria com caminho legal no Brasil (macro pela Clear; esporte pela Betfair/casas licenciadas).`;
  $("#scanner-switches").innerHTML = d.scanners.map((s) => `<div class="field"><div class="name">${esc(s.name)}</div><div class="ctl">${sw(`scanners.${s.name}.enabled`, s.enabled)}</div></div>`).join("");
  $$("#scanner-switches input[type=checkbox]").forEach((cb) => {
    cb.onchange = () => saveConfig({ [cb.dataset.path]: cb.checked }).then((ok) => { if (!ok) cb.checked = !cb.checked; });
  });
}

// ------------------------------------------------------------------ agente (todos os modelos + effort)
async function loadAgent() {
  if (!OV) await loadOverview();
  const schema = await api("/api/config");
  const sec = schema.sections.find((s) => s.id === "agent");
  const f = Object.fromEntries(sec.fields.map((x) => [x.key, x]));
  const opt = (field) => (field.rules.choices || []).map((c) => `<option value="${esc(c)}" ${c === field.value ? "selected" : ""}>${esc(c || "(sem reserva)")}</option>`).join("");
  const numField = (key, label, attrs) => `<div class="field"><div class="name">${label}</div><div class="ctl"><input class="input" type="number" ${attrs} data-path="agent.${key}" value="${f[key].value}"></div><div class="help">${esc(f[key].comment || "")}</div></div>`;
  $("#agent-settings").innerHTML = `<div class="card-head"><h2>Configuração do agente</h2></div>
    <div class="field"><div class="name">ligado</div><div class="ctl">${sw("agent.enabled", f.enabled.value)}</div></div>
    <div class="field"><div class="name">modelo</div><div class="ctl"><select class="input select-model" data-path="agent.model">${opt(f.model)}</select></div>
      <div class="help">Aliases (sonnet, opus, fable, haiku) usam sempre o mais novo da família; o ID completo fixa a versão. Paper: sonnet. Produção: o mais forte (fable/opus) com effort alto.</div></div>
    <div class="field"><div class="name">effort</div><div class="ctl"><select class="input" data-path="agent.effort">${opt(f.effort)}</select></div>
      <div class="help">low → max: quanto o modelo pensa e pesquisa por heartbeat (e quanto gasta da cota). O haiku ignora effort.</div></div>
    <div class="field"><div class="name">modelo reserva</div><div class="ctl"><select class="input select-model" data-path="agent.fallback_model">${opt(f.fallback_model)}</select></div>
      <div class="help">${esc(f.fallback_model.comment || "")}</div></div>
    ${numField("every_n_heartbeats", "a cada N heartbeats", 'min="1" step="1"')}
    <div class="field"><div class="name">janela (hora local)</div><div class="ctl"><input class="input" data-path="agent.active_hours" value="${esc(f.active_hours.value)}"></div><div class="help">${esc(f.active_hours.comment || "")}</div></div>
    ${numField("max_runs_per_day", "teto por dia", 'min="0" step="1"')}
    ${numField("max_research_per_heartbeat", "pesquisas a fundo por heartbeat", 'min="0" max="20" step="1"')}
    ${numField("max_buys_per_heartbeat", "compras a mercado por heartbeat", 'min="0" max="20" step="1"')}
    ${numField("timeout_minutes", "tempo máximo (min)", 'min="1" max="120" step="1"')}
    ${numField("model_weight", "peso do agente na mistura", 'min="0" max="1" step="0.05"')}
    <div class="field"><div class="name">segunda opinião cega</div><div class="ctl">${sw("agent.blind_second_opinion", f.blind_second_opinion.value)}</div><div class="help">${esc(f.blind_second_opinion.comment || "")}</div></div>
    <div class="field"><div class="name">exigir ação por heartbeat</div><div class="ctl">${sw("agent.require_action", f.require_action.value)}</div><div class="help">${esc(f.require_action.comment || "")}</div></div>
    <div class="field"><div class="name">usar o Chrome</div><div class="ctl">${sw("agent.chrome", f.chrome.value)}</div></div>
    <div class="row" style="justify-content:flex-end;margin-top:12px"><button class="btn primary" id="agent-save">Salvar e enviar PR</button></div>`;
  $("#agent-save").onclick = () => {
    const changes = {};
    $$("#agent-settings [data-path]").forEach((el) => {
      const v = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
      const key = el.dataset.path.split(".").pop();
      if (f[key] && v !== f[key].value) changes[el.dataset.path] = v;
    });
    if (!Object.keys(changes).length) return toast("Nada mudou.");
    saveConfig(changes).then(loadAgent);
  };
  const last = OV.agent.last || {};
  $("#agent-last").innerHTML = `<div class="card-head"><h2>Última execução</h2><span class="muted small">${esc(when(last.at))}</span></div>
    ${last.at ? `<div class="row small" style="margin-bottom:8px"><span class="${last.ok ? "good" : "bad"}">${last.ok ? "ok" : "falhou"}</span>
      <span class="muted">${num(last.seconds, 0)} s · ${last.turns ?? "–"} turnos · ações: ${esc((last.actions || []).join(" · ") || "nenhuma")}</span></div>
      ${(last.denied || []).length ? `<div class="warn small">Negado: ${esc(last.denied.join(" | "))}</div>` : ""}
      ${last.nudge ? `<div class="warn small">Terminou sem ação e foi cutucado: ${last.nudge.ok ? "respondeu" : "falhou"}.</div>` : ""}
      <div class="md">${md(last.ok ? last.summary : last.error || "")}</div>` : '<div class="empty">O agente ainda não rodou.</div>'}`;
  if (!HIST.length) {
    try { HIST = (await api("/api/history?limit=3000")).heartbeats || []; } catch (e) { HIST = []; }
  }
  const rows = HIST.filter((t) => t.agent || t.agent_skipped).slice(-80).reverse();
  $("#agent-history").innerHTML = rows.length ? `<table><thead><tr><th>Heartbeat</th><th>Quando</th><th>Resultado</th><th class="num">Duração</th><th class="num">Turnos</th><th>Ações</th><th>Detalhe</th></tr></thead><tbody>
    ${rows.map((t) => {
      const a = t.agent;
      return a ? `<tr><td>#${t.heartbeat}</td><td>${esc(when(t.start))}</td><td class="${a.ok ? "good" : "bad"}">${a.ok ? "ok" : "falhou"}</td>
          <td class="num">${num(a.seconds, 0)} s</td><td class="num">${a.turns ?? "–"}</td><td class="small">${esc((t.actions || []).join(" · ") || "—")}</td><td class="small">${esc(a.error || "")}</td></tr>`
        : `<tr><td>#${t.heartbeat}</td><td>${esc(when(t.start))}</td><td class="muted">não chamado</td><td></td><td></td><td></td><td class="small muted">${esc(t.agent_skipped)}</td></tr>`;
    }).join("")}</tbody></table>` : '<div class="empty">Sem histórico ainda.</div>';
}

// ------------------------------------------------------------------ laboratório
async function loadLab() {
  const d = await api("/api/lab");
  $("#lab-summary").textContent = `${num(d.forecasts, 0)} estimativas · ${num(d.resolved, 0)} mercados resolvidos`;
  $("#lab-table").innerHTML = d.rows.length ? `<table><thead><tr><th>Grupo</th><th class="num">N</th><th class="num">Brier agente</th><th class="num">Brier cego</th>
      <th class="num">Brier usado</th><th class="num">Brier mercado</th><th class="num">Habilidade</th><th class="num">Peso ótimo</th></tr></thead><tbody>
    ${d.rows.map((r) => `<tr${r.grupo === "todas" ? ' style="font-weight:600"' : ""}><td>${esc(r.grupo)}</td><td class="num">${r.n}</td>
      <td class="num">${r.brier_agente.toFixed(4)}</td><td class="num">${r.brier_cego != null ? r.brier_cego.toFixed(4) : "–"}</td>
      <td class="num">${r.brier_usado.toFixed(4)}</td><td class="num">${r.brier_mercado.toFixed(4)}</td>
      <td class="num ${tone(r.habilidade)}">${r.habilidade != null ? pct(r.habilidade, 1, true) : "–"}</td><td class="num">${r.peso_otimo != null ? r.peso_otimo.toFixed(2) : "–"}</td></tr>`).join("")}</tbody></table>`
    : '<div class="empty">Ainda sem estimativas resolvidas; o Brier aparece quando os primeiros mercados liquidarem.</div>';
  $("#lab-recent").innerHTML = d.recent.length ? `<table><thead><tr><th>Quando</th><th>Mercado</th><th>Lado</th><th class="num">Agente</th><th class="num">Cego</th>
      <th class="num">Usada</th><th class="num">Mercado</th><th>Origem</th><th>Nota</th></tr></thead><tbody>
    ${d.recent.map((r) => `<tr><td>${esc(when(r.ts))}</td><td><code>${esc(r.ticker)}</code></td><td>${side(r.side)}</td><td class="num">${pct(r.prob_raw, 0)}</td>
      <td class="num">${r.prob_blind != null ? pct(r.prob_blind, 0) : "–"}</td><td class="num">${r.prob_used != null ? pct(r.prob_used, 0) : "–"}</td>
      <td class="num">${r.market_price != null ? cents(r.market_price) : "–"}</td><td>${esc(r.source)}</td><td class="small">${esc((r.note || "").slice(0, 140))}</td></tr>`).join("")}</tbody></table>`
    : '<div class="empty">Nenhuma estimativa ainda.</div>';
}

// ------------------------------------------------------------------ briefing
async function loadBriefing() {
  const d = await api("/api/briefing");
  $("#briefing-at").textContent = d.at ? `gerado ${when(d.at)} (${rel(d.at)})` : "";
  $("#briefing").innerHTML = d.text ? md(d.text) : '<div class="empty">Nenhum briefing ainda.</div>';
}

// ------------------------------------------------------------------ cérebro
let BRAIN = null;
function renderBrainList() {
  const q = $("#brain-filter").value.trim().toLowerCase();
  const match = (s) => !q || String(s || "").toLowerCase().includes(q);
  const notes = BRAIN.notes.filter((n) => match(n.titulo) || match(n.event) || match(n.decisao) || match(n.categoria));
  const others = BRAIN.others.filter((o) => match(o.name) || match(o.folder));
  let html = `<div class="note-item" data-file="__journal"><div class="t">Diário de hoje</div><div class="m">${esc(BRAIN.journal.file)}</div></div>`;
  html += `<div class="group-title">Mercados (${BRAIN.total_notes})</div>`;
  html += notes.map((n) => `<div class="note-item" data-file="${esc(n.file)}"><div class="t">${esc(n.titulo)}</div>
      <div class="m"><span class="tag ${esc(n.decisao || "")}">${esc(n.decisao || "?")}</span>prob ${esc(n.prob || "–")} · preço ${esc(n.preco || "–")} · ${esc(n.categoria || "")}</div></div>`).join("") || '<div class="muted small">nenhuma nota</div>';
  let folder = "";
  for (const o of others) {
    if (o.folder !== folder) { folder = o.folder; html += `<div class="group-title">${esc(folder.replace(/^\d+ - /, ""))}</div>`; }
    html += `<div class="note-item" data-file="${esc(o.file)}"><div class="t">${esc(o.name)}</div></div>`;
  }
  $("#brain-notes").innerHTML = html;
  $$("#brain-notes .note-item").forEach((el) => (el.onclick = () => openNote(el.dataset.file)));
}
async function openNote(file) {
  $$("#brain-notes .note-item").forEach((el) => el.classList.toggle("active", el.dataset.file === file));
  if (file === "__journal") {
    $("#note-title").textContent = "Diário de hoje";
    $("#note-file").textContent = BRAIN.journal.file;
    $("#note-body").innerHTML = BRAIN.journal.text ? md(BRAIN.journal.text) : '<div class="empty">Nada registrado hoje ainda.</div>';
  } else {
    const d = await api("/api/note?path=" + encodeURIComponent(file));
    $("#note-title").textContent = file.split("/").pop().replace(/\.md$/, "");
    $("#note-file").textContent = file;
    $("#note-body").innerHTML = d.text ? md(d.text) : '<div class="empty">Nota vazia ou inexistente.</div>';
  }
  $$("#note-body a.wikilink").forEach((a) => {
    a.onclick = (e) => {
      e.preventDefault();
      const target = a.dataset.note.replace(/\.md$/, "") + ".md";
      openNote(target.includes("/") ? target : `${BRAIN.markets_dir}/${target}`);
    };
  });
}
async function loadBrain() {
  BRAIN = await api("/api/brain");
  $("#obsidian-link").href = "obsidian://open?path=" + encodeURIComponent(BRAIN.vault + "\\00 - Home.md");
  renderBrainList();
  const active = $("#brain-notes .note-item.active");
  openNote(active ? active.dataset.file : "__journal");
}

// ------------------------------------------------------------------ configuração
let SCHEMA = null;
const DIRTY = {};
function control(f) {
  const r = f.rules || {}, dis = r.readonly ? "disabled" : "", p = esc(f.path);
  if (f.type === "bool") return sw(f.path, f.value, !!r.readonly);
  if (f.type === "int" || f.type === "float") {
    const attrs = ["min", "max", "step"].filter((k) => r[k] != null).map((k) => `${k}="${r[k]}"`).join(" ");
    return `<input class="input" type="number" ${attrs} data-path="${p}" value="${esc(f.value)}" ${dis}>`;
  }
  if (f.type === "str" && r.choices) return `<select class="input" data-path="${p}" ${dis}>${[...new Set([f.value, ...r.choices])].map((c) => `<option value="${esc(c)}" ${c === f.value ? "selected" : ""}>${esc(c || "(vazio)")}</option>`).join("")}</select>`;
  if (f.type === "list") return `<input class="input wide" data-path="${p}" data-json="1" value="${esc(JSON.stringify(f.value))}" ${dis}>`;
  return `<input class="input" data-path="${p}" value="${esc(f.value)}" ${dis}>`;
}
function readControl(el) {
  if (el.type === "checkbox") return el.checked;
  if (el.type === "number") return el.value === "" ? null : Number(el.value);
  if (el.dataset.json) { try { return JSON.parse(el.value); } catch (e) { return el.value; } }
  return el.value;
}
function updateDirtyBar() {
  const n = Object.keys(DIRTY).length;
  $("#config-bar").classList.toggle("dirty", n > 0);
  $("#config-dirty").textContent = n ? `${n} alteração(ões) não salva(s): ${Object.keys(DIRTY).join(", ")}` : "Nenhuma alteração.";
  $("#config-save").disabled = !n;
}
async function loadConfig() {
  SCHEMA = await api("/api/config");
  for (const k of Object.keys(DIRTY)) delete DIRTY[k];
  $("#config-sections").innerHTML = SCHEMA.sections.map((s) => `<div class="card"><div class="card-head"><h2>${esc(s.label)}</h2><span class="muted small">[${esc(s.id)}]</span></div>
      ${s.fields.map((f) => `<div class="field ${f.rules.readonly ? "readonly" : ""}" data-field="${esc(f.path)}"><div class="name">${esc(f.key)}</div>
        <div class="ctl">${control(f)}</div>${f.comment || f.rules.note || f.rules.hint ? `<div class="help">${esc(f.comment || "")}${f.rules.note ? ` <i>(${esc(f.rules.note)})</i>` : ""}${f.rules.hint ? ` <i>${esc(f.rules.hint)}</i>` : ""}</div>` : ""}</div>`).join("")}
    </div>`).join("");
  const original = {};
  SCHEMA.sections.forEach((s) => s.fields.forEach((f) => (original[f.path] = JSON.stringify(f.value))));
  $$("#config-sections [data-path]").forEach((el) => {
    el.addEventListener(el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input", () => {
      const v = readControl(el), path = el.dataset.path;
      if (JSON.stringify(v) === original[path]) delete DIRTY[path]; else DIRTY[path] = v;
      el.closest(".field").classList.toggle("changed", path in DIRTY);
      updateDirtyBar();
    });
  });
  updateDirtyBar();
}
async function saveConfig(changes) {
  try {
    const r = await api("/api/config", { changes });
    toast(r.message || "Salvo.");
    setTimeout(refresh, 400);
    return true;
  } catch (e) {
    toast(e.message, true);
    return false;
  }
}

// ------------------------------------------------------------------ logs
async function loadLogs() {
  const d = await api("/api/logs?lines=600");
  const q = $("#log-filter").value.trim().toLowerCase();
  const view = $("#log-view");
  const atBottom = view.scrollTop + view.clientHeight >= view.scrollHeight - 30;
  view.innerHTML = d.lines.filter((l) => !q || l.toLowerCase().includes(q))
    .map((l) => `<span class="${/ ERROR /.test(l) ? "e" : / WARNING /.test(l) ? "w" : ""}">${esc(l)}</span>`).join("\n") || "(vazio)";
  if (atBottom) view.scrollTop = view.scrollHeight;
}

// ------------------------------------------------------------------ navegação e ciclo
const LOADERS = {
  overview: async () => { await loadOverview(); loadHistory().catch(() => {}); if (!SCHED) loadScheduler(); else renderScheduler(); },
  positions: loadPositions, orders: loadOrders, radar: loadRadar, strategies: loadStrategies, agent: loadAgent, lab: loadLab,
  briefing: loadBriefing, brain: loadBrain, config: loadConfig, logs: loadLogs,
};
let current = "overview";
function showTab(name) {
  current = name;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((s) => s.classList.toggle("active", s.id === "tab-" + name));
  try { localStorage.setItem("pa-tab", name); } catch (e) { /* sem storage, tudo bem */ }
  LOADERS[name]().catch((e) => toast(e.message, true));
}
async function refresh() {
  try {
    await loadOverview();
    if (current === "overview") loadHistory().catch(() => {});
  } catch (e) {
    $("#status-pill").className = "pill err";
    $("#status-pill").textContent = "sem conexão com o robô";
  }
}

$$("#tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
// Sol/lua: troco entre claro e escuro e guardo a escolha neste navegador (sem escolha, sigo o sistema).
$("#btn-theme").onclick = () => {
  const root = document.documentElement;
  const current = root.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  root.dataset.theme = current === "light" ? "dark" : "light";
  try { localStorage.setItem("pa-theme", root.dataset.theme); } catch (e) {}
};
$("#btn-pause").onclick =() => act(() => api(OV?.paused ? "/api/resume" : "/api/pause", {}), OV?.paused ? "Robô retomado." : "Robô pausado.").then(refresh);
$("#btn-hb").onclick = () => act(() => api("/api/heartbeat", { agent: $("#hb-agent").value })).then(() => setTimeout(refresh, 1500));
$("#config-reset").onclick = () => loadConfig();
$("#config-save").onclick = async () => {
  const changes = { ...DIRTY };
  if (await saveConfig(changes)) loadConfig();
};
$("#brain-filter").oninput = () => BRAIN && renderBrainList();
$("#log-filter").oninput = () => loadLogs();

let initial = "overview";
try { initial = localStorage.getItem("pa-tab") || "overview"; } catch (e) { /* ok */ }
showTab(LOADERS[initial] ? initial : "overview");
if (initial !== "overview") refresh();
loadScheduler();
setInterval(() => { if (!document.hidden) refresh(); }, 10000);
setInterval(() => { if (!document.hidden && current === "logs" && $("#log-auto").checked) loadLogs(); }, 5000);
setInterval(() => { if (!document.hidden) loadScheduler(); }, 60000);
setInterval(() => { if (OV) renderHeader(); }, 1000);
window.addEventListener("resize", () => { if (current === "overview") loadHistory().catch(() => {}); });
