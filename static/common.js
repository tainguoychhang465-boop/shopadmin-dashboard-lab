// common.js - shared by every page: API helper, formatters, sidebar menu, top bar.

const $ = (id) => document.getElementById(id);

// ---------- API helper ----------
// api("/api/x")                       -> GET JSON
// api("/api/x", {method, json})       -> send JSON body
// api("/api/x", {method, form})       -> send FormData (file upload)
async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.json !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.json);
  } else if (opts.form) {
    init.body = opts.form;
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch (_) { /* not JSON */ }
  if (!res.ok) throw new Error((data && data.error) || `${path} -> HTTP ${res.status}`);
  return data;
}

// ---------- formatters ----------
const fmtNumber = (n) => Number(n).toLocaleString("en-US");
const fmtMoney = (n, digits = 2) =>
  "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

function fmtDate(s, withTime = true) {
  const d = new Date(s.replace(" ", "T"));
  const date = d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  return withTime ? `${date} ${d.toTimeString().slice(0, 5)}` : date;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function showError(el, err) {
  el.innerHTML = `<div class="error"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(err.message)}</div>`;
}

async function safe(fn, el) {
  try { await fn(); } catch (err) { console.error(err); if (el) showError(el, err); }
}

// product photo (URL comes from the API); falls back to an icon if missing or broken
function productImg(p, cls = "") {
  if (!p.image) return `<i class="fa-regular fa-image no-img ${cls}"></i>`;
  return `<img class="${cls}" src="${escapeHtml(p.image)}" alt="${escapeHtml(p.name)}" loading="lazy"
           onerror="this.replaceWith(Object.assign(document.createElement('i'), {className: 'fa-regular fa-image no-img ${cls}'}))">`;
}

// small popup message at the bottom-right
function toast(message, type = "success") {
  let box = $("toasts");
  if (!box) {
    box = Object.assign(document.createElement("div"), { id: "toasts" });
    document.body.appendChild(box);
  }
  const t = document.createElement("div");
  t.className = `toast toast-${type}`;
  t.innerHTML = `<i class="fa-solid ${type === "error" ? "fa-circle-exclamation" : "fa-circle-check"}"></i> ${escapeHtml(message)}`;
  box.appendChild(t);
  setTimeout(() => t.classList.add("hide"), 3000);
  setTimeout(() => t.remove(), 3400);
}

// ---------- admin + notifications : /api/admin ----------
async function loadAdmin() {
  const a = await api("/api/admin");
  $("admin-name").textContent = a.name;
  if ($("welcome-name")) $("welcome-name").textContent = a.name;
  $("admin-role").textContent = a.role;
  $("admin-email").textContent = a.email;
  $("avatar").textContent = a.name.charAt(0).toUpperCase();
  $("notif-count").textContent = a.unread_count;
  $("notif-count").style.display = a.unread_count ? "flex" : "none";
  $("notif-menu").innerHTML = a.notifications.length
    ? a.notifications.map((n) =>
        `<div>${escapeHtml(n.message)}<small>${fmtDate(n.created_at)}</small></div>`).join("")
    : "<div>No new notifications</div>";
}

// ---------- sidebar : /api/menu ----------
async function loadMenu() {
  const page = document.body.dataset.page;  // "dashboard" or "products"
  const items = await api("/api/menu");
  $("menu").innerHTML = items.map((m) => {
    const right = m.children
      ? '<i class="fa-solid fa-chevron-down chev"></i>'
      : m.badge ? `<span class="badge">${m.badge}</span>` : "";
    const open = m.children && m.key === page ? "open" : "";
    const sub = m.children
      ? `<div class="submenu ${open}">${m.children.map((c) =>
          `<a href="${escapeHtml(c.href)}">${escapeHtml(c.label)}</a>`).join("")}</div>`
      : "";
    return `<a class="menu-item ${m.key === page ? "active" : ""} ${open}" data-key="${m.key}" href="${m.href || "#"}">
              <i class="fa-solid ${m.icon} icon"></i><span>${escapeHtml(m.label)}</span>${right}
            </a>${sub}`;
  }).join("");

  $("menu").querySelectorAll(".menu-item").forEach((el) => {
    el.addEventListener("click", (e) => {
      const sub = el.nextElementSibling;
      if (sub && sub.classList.contains("submenu")) {
        e.preventDefault();
        sub.classList.toggle("open");
        el.classList.toggle("open");
      } else if (el.getAttribute("href") === "#") {
        e.preventDefault();
      }
    });
  });
}

// ---------- top bar (menu toggle, notifications) ----------
function initShell() {
  safe(loadAdmin);
  safe(loadMenu, $("menu"));
  $("toggle-sidebar").addEventListener("click", () => $("sidebar").classList.toggle("collapsed"));
  $("notif-btn").addEventListener("click", (e) => { e.stopPropagation(); $("notif-menu").classList.toggle("show"); });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".notif")) $("notif-menu").classList.remove("show");
  });
}
