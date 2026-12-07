// Sofa Control - small helpers. htmx sends X-Sofa-Token from <body hx-headers>.
document.addEventListener("htmx:responseError", (ev) => {
  const t = ev.detail.target;
  if (t) t.innerHTML = '<p class="err">Błąd ' + ev.detail.xhr.status + ': ' + (ev.detail.xhr.responseText || '').slice(0, 400) + '</p>';
});
window.sofaToken = () => document.querySelector('meta[name="sofa-token"]').content;

// ---------------------------------------------------------------- log viewer (SSE)
// Buffer of the last 5000 lines, auto-scroll that pauses when scrolled up, filter
// all / errors / SOFA_SUMMARY. The event id is the byte offset (Last-Event-ID).
const LOG_MAX = 5000;

function summaryCard(json) {
  let s;
  try { s = JSON.parse(json); } catch (e) { return null; }
  const card = document.createElement("div");
  const v = s.verdict || "?";
  card.className = "sumcard v-" + v;
  const head = document.createElement("div");
  head.className = "sumcard-head";
  head.textContent = (s.stage || "SOFA_SUMMARY") + " · " + v;
  card.appendChild(head);
  const body = document.createElement("div");
  body.className = "sumcard-body";
  const m = s.metrics || {};
  const parts = [];
  for (const [k, val] of Object.entries(m)) {
    if (val === null || ["number", "boolean", "string"].includes(typeof val)) {
      if (typeof val === "string" && val.length > 80) continue;
      parts.push(k + " " + val);
    } else if (typeof val === "object" && !Array.isArray(val)) {
      const inner = Object.entries(val).filter(([, x]) => typeof x !== "object");
      if (inner.length && inner.length <= 8) parts.push(k + " {" + inner.map(([a, b]) => a + " " + b).join(", ") + "}");
    }
  }
  for (const k of ["run_id", "output_path", "aborted"]) if (s[k]) parts.push(k + " " + s[k]);
  if (s.sports) for (const [sp, x] of Object.entries(s.sports)) parts.push(sp + " " + (x.identified ?? "?") + "/" + (x.events ?? "?"));
  body.textContent = parts.join(" · ");
  card.appendChild(body);
  return card;
}

function initLogView(el) {
  if (el.dataset.ready) return;
  el.dataset.ready = "1";
  const out = el.querySelector(".lv-out");
  const status = el.querySelector(".lv-status");
  const auto = el.querySelector(".lv-auto");
  let filter = "all";
  let count = 0;
  el.querySelectorAll("[data-filter]").forEach((b) => b.addEventListener("click", () => {
    filter = b.dataset.filter;
    el.querySelectorAll("[data-filter]").forEach((x) => x.classList.toggle("on", x === b));
    out.dataset.filter = filter;
  }));
  out.addEventListener("scroll", () => {
    const atBottom = out.scrollHeight - out.scrollTop - out.clientHeight < 30;
    if (!atBottom && auto.checked && out.dataset.userScroll) auto.checked = false;
    if (atBottom) auto.checked = true;
  });
  out.addEventListener("wheel", () => { out.dataset.userScroll = "1"; });
  const es = new EventSource(el.dataset.src);
  es.addEventListener("meta", (ev) => { const m = JSON.parse(ev.data); status.textContent = "połączono · od bajtu " + m.offset + " z " + m.size; });
  es.addEventListener("reset", () => { out.innerHTML = ""; count = 0; status.textContent = "plik nadpisany - od początku"; });
  es.addEventListener("end", () => { status.textContent = "koniec pliku (bez śledzenia)"; es.close(); });
  es.addEventListener("lines", (ev) => {
    const batch = JSON.parse(ev.data);
    const frag = document.createDocumentFragment();
    for (const l of batch) {
      const row = document.createElement("div");
      row.className = "lv-line k-" + l.k;
      const ts = document.createElement("span");
      ts.className = "lv-ts";
      ts.textContent = l.at;
      row.appendChild(ts);
      if (l.k === "summary") {
        const card = summaryCard(l.t.slice("SOFA_SUMMARY: ".length));
        if (card) { row.appendChild(card); const raw = document.createElement("span"); raw.className = "lv-raw"; raw.textContent = l.t; row.appendChild(raw); }
        else row.appendChild(document.createTextNode(l.t));
      } else {
        row.appendChild(document.createTextNode(l.t));
      }
      frag.appendChild(row);
      count++;
    }
    out.appendChild(frag);
    while (count > LOG_MAX) { out.removeChild(out.firstChild); count--; }
    status.textContent = "na żywo · bajt " + ev.lastEventId + " · " + count + " linii w buforze";
    if (auto.checked) out.scrollTop = out.scrollHeight;
  });
  es.onerror = () => { status.textContent = "rozłączono - przeglądarka wznowi od ostatniego bajtu…"; };
  el._es = es;
}

function initAll(root) { (root || document).querySelectorAll(".logview").forEach(initLogView); }
document.addEventListener("DOMContentLoaded", () => initAll());
document.addEventListener("htmx:afterSwap", (ev) => initAll(ev.detail.target));
