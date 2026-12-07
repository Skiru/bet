// Sofa Control - small helpers. htmx sends X-Sofa-Token from <body hx-headers>.
document.addEventListener("htmx:responseError", (ev) => {
  const t = ev.detail.target;
  if (t) t.innerHTML = '<p class="err">Błąd ' + ev.detail.xhr.status + ': ' + (ev.detail.xhr.responseText || '').slice(0, 400) + '</p>';
});
window.sofaToken = () => document.querySelector('meta[name="sofa-token"]').content;
