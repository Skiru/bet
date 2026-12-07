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

// ---------------------------------------------------------------- conversations (/kupon, /sofa-analyze)
// Tabs, the hour strip as a window picker (click start, then end), quick windows and a live
// preview of the exact command the panel sends (mirrors agents.kupon_args / analyze_args).
// Counts on the strip are the coupon probe's; nothing here decides a leg.
const pad2 = (n) => String(n).padStart(2, "0");

function talkHours(form) { return [...form.querySelectorAll(".hourstrip .hr")]; }

function talkNowHour(form) {
  const now = form.querySelector(".hourstrip .hr.now");
  return now ? Number(now.dataset.h) : new Date().getHours();
}

function talkParseWindow(v) {
  const m = /^(\d{1,2})(?::(\d{2}))?-(\d{1,2})(?::(\d{2}))?$/.exec((v || "").trim());
  if (!m) return null;
  const a = Number(m[1]);
  let b = Number(m[3]);
  if (m[4] && Number(m[4]) > 0) b += 1;
  return { a: a % 24, b: b === 24 ? 24 : b % 24 };
}

function talkSelect(form) {
  const hours = talkHours(form);
  hours.forEach((h) => h.classList.remove("sel", "sel-a", "sel-b"));
  const w = talkParseWindow(form.querySelector("[data-window]").value);
  const sum = form.querySelector("[data-window-sum]");
  if (!w) {
    if (sum) sum.textContent = form.dataset.pane === "kupon" ? "Nie wybrano okna." : "Cały dzień.";
    return;
  }
  // first matching start hour that has not passed (else the first one), then forward to the end
  let i = hours.findIndex((h) => Number(h.dataset.h) === w.a && !h.classList.contains("past"));
  if (i < 0) i = hours.findIndex((h) => Number(h.dataset.h) === w.a);
  let legs = 0, events = 0, builders = 0, past = 0, n = 0;
  if (i >= 0) {
    for (let j = i; j < hours.length; j++) {
      const h = hours[j];
      if (j > i && Number(h.dataset.h) === w.b % 24) break;
      h.classList.add("sel");
      legs += Number(h.dataset.legs); events += Number(h.dataset.events); builders += Number(h.dataset.builders);
      if (h.classList.contains("past")) past += Number(h.dataset.legs);
      n++;
      if (n >= 24) break;
    }
    const sel = hours.filter((h) => h.classList.contains("sel"));
    if (sel.length) { sel[0].classList.add("sel-a"); sel[sel.length - 1].classList.add("sel-b"); }
  }
  if (sum) {
    const v = form.querySelector("[data-window]").value.trim();
    sum.innerHTML = hours.length
      ? `Okno <b>${v}</b>: <b>${legs}</b> nóg kuponu dnia w <b>${events}</b> meczach` +
        (builders ? `, ${builders} builderów` : "") +
        (past ? ` · <span class="warn">${past} nóg już się zaczęło</span>` : "")
      : `Okno <b>${v}</b>.`;
  }
}

function talkPreview(form) {
  const f = new FormData(form);
  const get = (k) => (f.get(k) || "").toString().trim();
  const parts = [form.dataset.cmd];
  if (form.dataset.pane === "kupon") {
    parts.push(get("window") || "‹okno›");
    let t = get("target");
    if (t === "inne") t = get("target_custom");
    t = t.replace(",", ".");
    if (t) parts.push(t.startsWith("~") ? t : "~" + t);
    if (get("slips") && get("slips") !== "1") parts.push("x" + get("slips"));
    if (get("max_legs")) parts.push(`max ${get("max_legs")} nogi`);
    if (f.get("builders")) parts.push("buildery");
    if (f.get("safest")) parts.push("pewny");
    if (f.get("no_shaky")) parts.push("bez chwiejnych");
  } else {
    if (get("window")) parts.push("okno " + get("window"));
    if (get("extra")) parts.push("dodatkowo: " + get("extra"));
    if (f.get("section")) parts.push(("sekcja " + get("section_n")).trim());
  }
  form.querySelector("[data-preview]").textContent = parts.join(" ");
}

function talkRefresh(form) { talkSelect(form); talkPreview(form); }

document.addEventListener("click", (ev) => {
  const tab = ev.target.closest(".talk-tab");
  if (tab) {
    const root = tab.closest("[data-talk]");
    root.querySelectorAll(".talk-tab").forEach((t) => t.classList.toggle("on", t === tab));
    root.querySelectorAll(".talk-pane").forEach((p) => p.classList.toggle("on", p.dataset.pane === tab.dataset.tab));
    return;
  }
  const hr = ev.target.closest(".hourstrip .hr");
  if (hr) {
    const form = hr.closest("form");
    const input = form.querySelector("[data-window]");
    const h = Number(hr.dataset.h);
    const pending = form.dataset.pickStart;
    if (pending === undefined || pending === "") {
      form.dataset.pickStart = hr.dataset.key;
      input.value = `${h}-${h + 1 === 24 ? 24 : (h + 1) % 24}`;
      form.classList.add("picking");
    } else {
      const startKey = pending;
      const start = talkHours(form).find((x) => x.dataset.key === startKey);
      const a = start ? Number(start.dataset.h) : h;
      if (hr.dataset.key < startKey) {
        input.value = `${h}-${a + 1 === 24 ? 24 : (a + 1) % 24}`;
      } else {
        input.value = `${a}-${h + 1 === 24 ? 24 : (h + 1) % 24}`;
      }
      form.dataset.pickStart = "";
      form.classList.remove("picking");
    }
    talkRefresh(form);
    return;
  }
  const quick = ev.target.closest("[data-quick-span]");
  if (quick) {
    const form = quick.closest("form");
    const input = form.querySelector("[data-window]");
    const span = quick.dataset.quickSpan;
    const now = talkNowHour(form);
    if (span === "clear") input.value = "";
    else if (span === "midnight") input.value = `${now}-24`;
    else { const e = now + Number(span); input.value = `${now}-${e === 24 ? 24 : e % 24}`; }
    form.dataset.pickStart = "";
    form.classList.remove("picking");
    talkRefresh(form);
  }
});

document.addEventListener("input", (ev) => {
  const form = ev.target.closest(".talk-pane");
  if (!form) return;
  if (ev.target.matches("[data-custom-for]")) {
    const radio = form.querySelector(`input[name="${ev.target.dataset.customFor}"][value="inne"]`);
    if (radio) radio.checked = true;
  }
  if (ev.target.matches("[data-window]")) form.dataset.pickStart = "";
  talkRefresh(form);
});
document.addEventListener("change", (ev) => {
  const form = ev.target.closest(".talk-pane");
  if (form) talkRefresh(form);
});
document.addEventListener("htmx:afterSwap", () => document.querySelectorAll(".talk-pane").forEach(talkRefresh));
