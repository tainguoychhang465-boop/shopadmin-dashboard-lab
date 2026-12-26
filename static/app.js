// app.js - loads every piece of the dashboard from the Python (Flask) API.

let salesChart = null;
let statusChart = null;

const STATUS_COLORS = { Completed: "#2f6bff", Pending: "#fba92c", Cancelled: "#12b07c" };
const CARD_ICONS = {
  orders: "fa-bag-shopping",
  revenue: "fa-circle-dollar-to-slot",
  customers: "fa-user-group",
  products: "fa-cube",
};

// helpers (api, fmtMoney, escapeHtml, productImg, safe...) come from common.js

const getDays = () => $("range-select").value;

// ---------- KPI cards : /api/stats ----------
async function loadStats() {
  const data = await api(`/api/stats?days=${getDays()}`);
  $("cards").innerHTML = data.cards.map((c) => {
    const value = c.format === "currency" ? fmtMoney(c.value, 0) : fmtNumber(c.value);
    let change = "";
    if (c.change !== null) {
      const up = c.change >= 0;
      change = `<span><i class="fa-solid fa-arrow-${up ? "up" : "down"}"></i> ${Math.abs(c.change)}%</span>`;
    }
    return `<div class="card card-${c.key}">
              <i class="fa-solid ${CARD_ICONS[c.key]} card-icon"></i>
              <div class="info">
                <div class="value">${value}</div>
                <div class="meta"><span>${escapeHtml(c.label)}</span>${change}</div>
              </div>
            </div>`;
  }).join("");
}

// ---------- line chart : /api/sales-overview ----------
async function loadSales() {
  const d = await api(`/api/sales-overview?days=${getDays()}`);
  const ctx = $("sales-chart").getContext("2d");
  const gradient = ctx.createLinearGradient(0, 0, 0, 230);
  gradient.addColorStop(0, "rgba(47,107,255,0.25)");
  gradient.addColorStop(1, "rgba(47,107,255,0.02)");

  const datasets = [
    { label: "This Period", data: d.this_period, borderColor: "#2f6bff", backgroundColor: gradient,
      fill: true, tension: 0.35, pointRadius: 3, borderWidth: 2.5 },
    { label: "Last Period", data: d.last_period, borderColor: "#a9c3fb", backgroundColor: "rgba(169,195,251,0.15)",
      fill: true, tension: 0.35, pointRadius: 3, borderWidth: 2 },
  ];

  if (salesChart) {
    salesChart.data.labels = d.labels;
    salesChart.data.datasets.forEach((ds, i) => (ds.data = datasets[i].data));
    salesChart.update();
    return;
  }
  salesChart = new Chart(ctx, {
    type: "line",
    data: { labels: d.labels, datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${fmtMoney(c.parsed.y)}` } },
      },
      scales: {
        y: { beginAtZero: true, ticks: { callback: (v) => (v >= 1000 ? v / 1000 + "k" : v) },
             grid: { color: "#eef1f6" } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 6 } },
      },
    },
  });
}

// ---------- donut chart : /api/order-status ----------
async function loadOrderStatus() {
  const d = await api(`/api/order-status?days=${getDays()}`);
  $("status-total").textContent = fmtNumber(d.total);
  $("status-list").innerHTML = d.statuses.map((s) =>
    `<li><i class="dot" style="background:${STATUS_COLORS[s.status]}"></i>
         <div>${s.status}<b>${s.percent}%</b></div></li>`).join("");

  const labels = d.statuses.map((s) => s.status);
  const values = d.statuses.map((s) => s.count);
  if (statusChart) {
    statusChart.data.datasets[0].data = values;
    statusChart.update();
    return;
  }
  statusChart = new Chart($("status-chart"), {
    type: "doughnut",
    data: { labels, datasets: [{ data: values, backgroundColor: labels.map((l) => STATUS_COLORS[l]),
                                 borderColor: "#fff", borderWidth: 3 }] },
    options: { cutout: "62%", plugins: { legend: { display: false } } },
  });
}

// ---------- table : /api/recent-orders ----------
async function loadRecentOrders(limit = 5) {
  const rows = await api(`/api/recent-orders?limit=${limit}`);
  $("orders-body").innerHTML = rows.map((o, i) => `
    <tr>
      <td>${i + 1}</td>
      <td>#${o.id}</td>
      <td>${escapeHtml(o.customer)}</td>
      <td>${fmtMoney(o.total)}</td>
      <td><span class="pill pill-${o.status}">${o.status}</span></td>
      <td>${fmtDate(o.created_at)}</td>
      <td><button class="btn" data-order="${o.id}">View</button></td>
    </tr>`).join("");
}

// ---------- order modal : /api/orders/<id> ----------
async function openOrder(id) {
  $("modal").classList.add("show");
  $("modal-body").innerHTML = "Loading…";
  try {
    const o = await api(`/api/orders/${id}`);
    $("modal-body").innerHTML = `
      <h3>Order #${o.id}</h3>
      <p class="muted">${escapeHtml(o.customer)} · ${escapeHtml(o.email)}</p>
      <p class="muted">${fmtDate(o.created_at)} · <span class="pill pill-${o.status}">${o.status}</span></p>
      <div class="items">
        ${o.items.map((it) => `<div><span>${productImg(it, "thumb")} ${escapeHtml(it.name)} × ${it.quantity}</span>
                                    <span>${fmtMoney(it.unit_price * it.quantity)}</span></div>`).join("")}
      </div>
      <h3 style="text-align:right">Total: ${fmtMoney(o.total)}</h3>`;
  } catch (err) {
    showError($("modal-body"), err);
  }
}

// ---------- top products : /api/top-products ----------
async function loadTopProducts(limit = 4) {
  const rows = await api(`/api/top-products?days=${getDays()}&limit=${limit}`);
  const max = Math.max(...rows.map((r) => r.sold), 1);
  $("top-list").innerHTML = rows.map((p) => `
    <li>
      <div class="p-icon">${productImg(p)}</div>
      <div class="p-name">${escapeHtml(p.name)}</div>
      <div class="bar"><span style="width:${(p.sold / max) * 100}%"></span></div>
      <div class="sold">${fmtNumber(p.sold)} sold</div>
    </li>`).join("");
}

// ---------- search : /api/search ----------
let searchTimer = null;
function setupSearch() {
  const input = $("search-input");
  const box = $("search-results");
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = input.value.trim();
    if (q.length < 2) { box.classList.remove("show"); return; }
    searchTimer = setTimeout(async () => {
      try {
        const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
        let html = "";
        if (r.products.length) {
          html += "<h4>Products</h4>" + r.products.map((p) =>
            `<div class="result" data-product="${escapeHtml(p.name)}"><span>${productImg(p, "thumb")} ${escapeHtml(p.name)}</span><span>${fmtMoney(p.price)}</span></div>`).join("");
        }
        if (r.orders.length) {
          html += "<h4>Orders</h4>" + r.orders.map((o) =>
            `<div class="result" data-order="${o.id}"><span>#${o.id} · ${escapeHtml(o.customer)}</span>
             <span class="pill pill-${o.status}">${o.status}</span></div>`).join("");
        }
        box.innerHTML = html || '<div class="empty">No results</div>';
        box.classList.add("show");
      } catch (err) {
        showError(box, err);
        box.classList.add("show");
      }
    }, 250);
  });
  box.addEventListener("click", (e) => {
    const prod = e.target.closest("[data-product]");
    if (prod) { location.href = `/products?q=${encodeURIComponent(prod.dataset.product)}`; return; }
    const row = e.target.closest("[data-order]");
    if (row) { box.classList.remove("show"); openOrder(row.dataset.order); }
  });
}

// ---------- load everything ----------
async function loadDashboard() {
  await Promise.all([
    safe(loadStats, $("cards")),
    safe(loadSales, $("sales-chart").parentElement),
    safe(loadOrderStatus, $("status-list")),
    safe(() => loadRecentOrders(), $("orders-body")),
    safe(() => loadTopProducts(), $("top-list")),
  ]);
  $("updated-at").textContent = "Last updated: " + new Date().toLocaleTimeString();
}

document.addEventListener("DOMContentLoaded", () => {
  initShell();  // sidebar + top bar (common.js)
  loadDashboard();
  setupSearch();

  $("range-select").addEventListener("change", loadDashboard);
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search")) $("search-results").classList.remove("show");
  });

  $("orders-body").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-order]");
    if (btn) openOrder(btn.dataset.order);
  });
  $("view-all-orders").addEventListener("click", (e) => { e.preventDefault(); safe(() => loadRecentOrders(15)); });
  $("view-all-products").addEventListener("click", (e) => { e.preventDefault(); safe(() => loadTopProducts(10)); });
  $("modal-close").addEventListener("click", () => $("modal").classList.remove("show"));
  $("modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("modal").classList.remove("show"); });

  setInterval(loadDashboard, 60000); // auto refresh every minute
});
