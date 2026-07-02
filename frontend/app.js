/* Fraud Skorlama Konsolu — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
   İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE. */
/* =========================================================================
   Fraud Skorlama Konsolu — istemci
   Gateway'e WebSocket ile bağlanır; skorlanan işlemleri risk göstergesi,
   açıklanabilir sinyal dökümü ve canlı akış olarak gösterir.
   ========================================================================= */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = {
    ws: $("ws"), wsLabel: $("wsLabel"), runBtn: $("runBtn"), resetBtn: $("resetBtn"), scenario: $("scenario"),
    kTotal: $("kTotal"), kOk: $("kOk"), kRev: $("kRev"), kBad: $("kBad"), kAvg: $("kAvg"), kRate: $("kRate"),
    gArc: $("gArc"), gScore: $("gScore"), gDecision: $("gDecision"), gMeta: $("gMeta"), gTag: $("gTag"),
    reasons: $("reasons"), feed: $("feed"), empty: $("empty"), counts: $("counts"),
  };
  const ARC_LEN = Math.PI * 80; // ~251.3
  const nf = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  let total = 0, ok = 0, rev = 0, bad = 0, scoreSum = 0;

  const decClass = (d) => (d === "ONAY" ? "ok" : d === "İNCELEME" ? "warn" : "bad");
  const escapeHtml = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

  function paintGauge(score, decision) {
    const cls = decClass(decision);
    const color = cls === "ok" ? "var(--ok)" : cls === "warn" ? "var(--warn)" : "var(--bad)";
    el.gArc.style.stroke = color;
    el.gArc.style.strokeDashoffset = ARC_LEN * (1 - Math.min(score, 100) / 100);
    el.gScore.textContent = score;
    el.gScore.style.fill = color;
    el.gDecision.textContent = decision;
    el.gDecision.className = "decision " + cls;
  }

  function renderReasons(reasons) {
    el.reasons.innerHTML = "";
    if (!reasons || !reasons.length) return;
    for (const r of reasons) {
      const pts = r.points || 0;
      let sev = "sev-lo";
      if (r.code === "clean") sev = "clean";
      else if (pts >= 40) sev = "sev-hi";
      else if (pts >= 20) sev = "sev-md";
      const w = Math.max(4, Math.min(pts, 100));
      const div = document.createElement("div");
      div.className = "reason " + sev;
      div.innerHTML =
        `<span class="reason-label">${escapeHtml(r.label)}</span>` +
        `<span class="reason-pts">${pts > 0 ? "+" + pts : "0"}</span>` +
        `<span class="reason-bar"><span style="width:${w}%"></span></span>`;
      el.reasons.appendChild(div);
    }
  }

  function addFeedRow(m) {
    if (el.empty) { el.empty.remove(); el.empty = null; }
    const cls = decClass(m.decision);
    const t = new Date(m.ts || Date.now());
    const hh = String(t.getHours()).padStart(2, "0") + ":" + String(t.getMinutes()).padStart(2, "0") + ":" + String(t.getSeconds()).padStart(2, "0");
    const badge = m.decision === "ONAY" ? "ok" : m.decision === "İNCELEME" ? "warn" : "bad";
    const tr = document.createElement("tr");
    if (cls === "bad") tr.className = "dec-bad"; else if (cls === "warn") tr.className = "dec-warn";
    tr.innerHTML =
      `<td class="m">${hh}</td>` +
      `<td class="m">${m.card || "—"}</td>` +
      `<td class="num m">${nf.format(m.amount || 0)} ₺</td>` +
      `<td>${escapeHtml(m.merchant || "—")}</td>` +
      `<td>${escapeHtml(m.mccLabel || m.mcc || "—")}</td>` +
      `<td>${m.channel || "—"}</td>` +
      `<td>${escapeHtml(m.city || "—")}</td>` +
      `<td class="num"><span class="score-chip ${cls}">${m.score}</span></td>` +
      `<td><span class="badge ${badge}">${m.decision}</span></td>`;
    el.feed.prepend(tr);
    while (el.feed.children.length > 15) el.feed.removeChild(el.feed.lastChild);
  }

  function onScored(m) {
    paintGauge(m.score, m.decision);
    el.gTag.textContent = `${m.card} · ${nf.format(m.amount)} ₺`;
    el.gMeta.textContent = `${m.merchant} · ${m.mccLabel || m.mcc} · ${m.city} · ${m.channel}`;
    renderReasons(m.reasons);
    addFeedRow(m);

    total++; scoreSum += m.score;
    if (m.decision === "ONAY") ok++; else if (m.decision === "İNCELEME") rev++; else bad++;
    el.kTotal.textContent = total;
    el.kOk.textContent = ok; el.kRev.textContent = rev; el.kBad.textContent = bad;
    el.kAvg.textContent = Math.round(scoreSum / total);
    el.kRate.textContent = "%" + Math.round(((rev + bad) / total) * 100);
    el.counts.textContent = `${total} işlem · ${ok} onay · ${rev} inceleme · ${bad} red`;
  }

  function resetUI() {
    total = ok = rev = bad = scoreSum = 0;
    el.kTotal.textContent = "0"; el.kOk.textContent = "0"; el.kRev.textContent = "0"; el.kBad.textContent = "0";
    el.kAvg.textContent = "—"; el.kRate.textContent = "—"; el.counts.textContent = "—";
    el.gArc.style.strokeDashoffset = ARC_LEN; el.gScore.textContent = "--"; el.gScore.style.fill = "var(--ink)";
    el.gDecision.textContent = "—"; el.gDecision.className = "decision"; el.gTag.textContent = "—";
    el.gMeta.textContent = "İşlem bekleniyor";
    el.reasons.innerHTML = `<div class="reasons-empty">Bir senaryo seçip “İşlem Gönder”e basın.</div>`;
    el.feed.innerHTML = `<tr id="empty"><td colspan="9" class="empty">Henüz işlem yok.</td></tr>`;
    el.empty = $("empty");
  }

  function handle(m) {
    if (m.type === "scored") onScored(m);
    else if (m.type === "reset") resetUI();
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => { el.ws.className = "wsdot on"; el.wsLabel.textContent = "Canlı bağlantı"; };
    ws.onclose = () => { el.ws.className = "wsdot off"; el.wsLabel.textContent = "Bağlantı koptu — yeniden deneniyor"; setTimeout(connect, 1500); };
    ws.onerror = () => ws.close();
    ws.onmessage = (e) => { let m; try { m = JSON.parse(e.data); } catch { return; } handle(m); };
  }

  async function loadScenarios() {
    try {
      const list = await (await fetch("/api/scenarios")).json();
      el.scenario.innerHTML = `<option value="">Rastgele senaryo</option>` +
        list.map((s) => `<option value="${s.key}">${s.name}</option>`).join("");
    } catch { el.scenario.innerHTML = `<option value="">Rastgele senaryo</option>`; }
  }

  async function run() {
    el.runBtn.disabled = true;
    const v = el.scenario.value;
    try {
      await fetch("/api/simulate", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(v ? { scenario: v } : {}) });
    } catch (e) { el.gMeta.textContent = "İstek hatası: " + e.message; }
    finally { setTimeout(() => { el.runBtn.disabled = false; }, 900); }
  }

  async function reset() {
    try { await fetch("/api/reset", { method: "POST" }); } catch {}
    resetUI();
  }

  el.gArc.style.strokeDashoffset = ARC_LEN;
  el.runBtn.addEventListener("click", run);
  el.resetBtn.addEventListener("click", reset);
  loadScenarios();
  connect();
})();
