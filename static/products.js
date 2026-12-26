// products.js - Product Management page. All data goes through the Flask API (products_api.py).

const state = { page: 1, per_page: 10, q: "", status: "all", category_id: "", sort: "newest" };
const selected = new Set();       // selected product ids (kept across pages)
let rowsById = {};                // products currently shown in the table
let categories = [];
let editing = null;               // product being edited (null = adding)
let imageFile = null;             // new image chosen in the form
let stockProduct = null;          // product open in the stock modal
let stockMode = "add";

const TABS = [
  ["all", "All"], ["Published", "Published"], ["Draft", "Drafts"], ["Inactive", "Inactive"],
  ["low_stock", "Low stock"], ["out_of_stock", "Out of stock"], ["Archived", "Archived"],
];

// ---------- modal helpers ----------
const openModal = (id) => $(id).classList.add("show");
const closeModal = (id) => $(id).classList.remove("show");

let confirmResolve = null;
function confirmDialog(title, text, okLabel = "Delete") {
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-ok").textContent = okLabel;
  openModal("confirm-modal");
  return new Promise((resolve) => { confirmResolve = resolve; });
}
function closeConfirm(result) {
  closeModal("confirm-modal");
  if (confirmResolve) confirmResolve(result);
  confirmResolve = null;
}

// ---------- summary cards : /api/products/summary ----------
async function loadSummary() {
  const s = await api("/api/products/summary");
  const cards = [
    { icon: "fa-cube", cls: "ic-blue", label: "Total products", value: fmtNumber(s.total),
      left: `<span class="up">+${fmtNumber(s.new_7d)} new</span>`, right: "Last 7 days" },
    { icon: "fa-sack-dollar", cls: "ic-green", label: "Stock value", value: fmtMoney(s.stock_value, 0),
      left: `${fmtNumber(s.units)} units`, right: `${s.categories} categories` },
    { icon: "fa-triangle-exclamation", cls: "ic-orange", label: "Low stock", value: fmtNumber(s.low_stock),
      left: `<span class="warn">Below 10 units</span>`, right: "View →", tab: "low_stock" },
    { icon: "fa-box-open", cls: "ic-red", label: "Out of stock", value: fmtNumber(s.out_of_stock),
      left: `<span class="down">Needs restock</span>`, right: "View →", tab: "out_of_stock" },
  ];
  $("p-cards").innerHTML = cards.map((c) => `
    <div class="p-card ${c.tab ? "clickable" : ""}" ${c.tab ? `data-tab="${c.tab}"` : ""}>
      <div class="p-card-head"><i class="fa-solid ${c.icon} ${c.cls}"></i>${c.label}</div>
      <div class="p-card-body">
        <div class="p-card-value">${c.value}</div>
        <div class="p-card-foot"><span>${c.left}</span><span>${c.right}</span></div>
      </div>
    </div>`).join("");
}

// ---------- categories : /api/categories ----------
async function loadCategories() {
  const data = await api("/api/categories");
  categories = data.items;
  const opts = categories.map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join("");
  const current = $("f-category").value;
  $("f-category").innerHTML = `<option value="">All categories</option>${opts}` +
    (data.uncategorized ? `<option value="none">Uncategorized (${data.uncategorized})</option>` : "");
  $("f-category").value = [...$("f-category").options].some((o) => o.value === current) ? current : "";
  $("f-category-id").innerHTML = `<option value="">— Uncategorized —</option>${opts}`;
  renderCategoryList(data.uncategorized);
}

function renderCategoryList(uncategorized = 0) {
  $("cat-list").innerHTML = categories.map((c) => `
    <li data-id="${c.id}">
      <div class="cat-info">
        <b>${escapeHtml(c.name)}</b>
        <div class="sub">${escapeHtml(c.description) || "No description"}</div>
      </div>
      <button class="cat-count" data-filter="${c.id}" title="Show these products">${fmtNumber(c.product_count)} products</button>
      <div class="row-actions">
        <button data-act="edit" title="Rename"><i class="fa-solid fa-pen"></i></button>
        <button data-act="delete" class="del" title="Delete"><i class="fa-regular fa-trash-can"></i></button>
      </div>
    </li>`).join("") +
    (uncategorized ? `<li><div class="cat-info"><b>Uncategorized</b><div class="sub">Products without a category</div></div>
       <button class="cat-count" data-filter="none">${fmtNumber(uncategorized)} products</button></li>` : "") ||
    '<li class="muted">No categories yet</li>';
}

// ---------- product list : /api/products ----------
async function loadProducts() {
  const params = new URLSearchParams(state);
  const data = await api(`/api/products?${params}`);
  if (data.page > data.pages) { state.page = data.pages; return loadProducts(); }
  rowsById = Object.fromEntries(data.items.map((p) => [p.id, p]));
  renderTabs(data.counts);
  renderRows(data.items, data.low_stock_limit);
  renderPager(data);
  updateBulkBar();
}

function renderTabs(counts) {
  $("tabs").innerHTML = TABS.map(([key, label]) =>
    `<button data-tab="${key}" class="${state.status === key ? "active" : ""}">${label}<small>${fmtNumber(counts[key] ?? 0)}</small></button>`
  ).join("");
}

function statusBadge(p, lowLimit) {
  if (p.stock === 0 && p.status === "Published") return '<span class="status st-Out">Out of Stock</span>';
  return `<span class="status st-${p.status}">${p.status}</span>`;
}

function renderRows(items, lowLimit) {
  if (!items.length) {
    $("p-body").innerHTML = `<tr class="empty-row"><td colspan="7"><i class="fa-solid fa-box-open"></i>No products found</td></tr>`;
    $("check-all").checked = false;
    return;
  }
  $("p-body").innerHTML = items.map((p) => {
    const stockTag = p.stock === 0 ? '<span class="tag tag-out">Out</span>'
      : p.stock < lowLimit ? '<span class="tag tag-low">Low</span>' : "";
    return `
    <tr data-id="${p.id}" class="${selected.has(p.id) ? "selected" : ""}">
      <td><input type="checkbox" class="row-check" ${selected.has(p.id) ? "checked" : ""} aria-label="Select ${escapeHtml(p.name)}"></td>
      <td>
        <div class="prod">
          <div class="prod-img">${productImg(p)}</div>
          <div><div class="prod-name">${escapeHtml(p.name)}</div><div class="sub">${escapeHtml(p.category)}</div></div>
        </div>
      </td>
      <td><div>#${escapeHtml(p.sku)}</div><div class="sub">${fmtDate(p.created_at, false)}</div></td>
      <td><div>${fmtMoney(p.price)}</div><div class="sub">Cost ${fmtMoney(p.cost_price)}</div></td>
      <td><div class="stock-cell">${fmtNumber(p.stock)} ${stockTag}</div></td>
      <td>${statusBadge(p, lowLimit)}</td>
      <td>
        <div class="row-actions">
          <button data-act="stock" title="Manage stock"><i class="fa-solid fa-boxes-stacked"></i></button>
          <button data-act="edit" title="Edit"><i class="fa-solid fa-pen"></i></button>
          <button data-act="delete" class="del" title="Delete"><i class="fa-regular fa-trash-can"></i></button>
        </div>
      </td>
    </tr>`;
  }).join("");
  $("check-all").checked = items.every((p) => selected.has(p.id));
}

function renderPager({ total, page, pages, per_page }) {
  const from = total ? (page - 1) * per_page + 1 : 0;
  $("pager-info").textContent = `Showing ${fmtNumber(from)}–${fmtNumber(Math.min(page * per_page, total))} of ${fmtNumber(total)} products`;
  const nums = [];
  for (let i = 1; i <= pages; i++) {
    if (i === 1 || i === pages || Math.abs(i - page) <= 1) nums.push(i);
    else if (nums[nums.length - 1] !== "…") nums.push("…");
  }
  $("pages").innerHTML =
    `<button data-page="${page - 1}" ${page <= 1 ? "disabled" : ""} aria-label="Previous"><i class="fa-solid fa-chevron-left"></i></button>` +
    nums.map((n) => n === "…" ? "<span>…</span>"
      : `<button data-page="${n}" class="${n === page ? "active" : ""}">${n}</button>`).join("") +
    `<button data-page="${page + 1}" ${page >= pages ? "disabled" : ""} aria-label="Next"><i class="fa-solid fa-chevron-right"></i></button>`;
}

const refresh = () => Promise.all([safe(loadProducts, $("p-body")), safe(loadSummary, $("p-cards"))]);

// ---------- selection + bulk actions ----------
function updateBulkBar() {
  $("bulk-count").textContent = `${selected.size} Selected`;
  $("bulk-bar").classList.toggle("show", selected.size > 0);
  if (!selected.size) $("bulk-menu").classList.remove("show");
}

function toggleRow(id, on) {
  on ? selected.add(id) : selected.delete(id);
  const tr = document.querySelector(`tr[data-id="${id}"]`);
  if (tr) { tr.classList.toggle("selected", on); tr.querySelector(".row-check").checked = on; }
}

async function bulkDelete() {
  const n = selected.size;
  if (!(await confirmDialog(`Delete ${n} product${n > 1 ? "s" : ""}?`, "This permanently removes the selected products and their images."))) return;
  try {
    const r = await api("/api/products/bulk", { method: "POST", json: { action: "delete", ids: [...selected] } });
    selected.clear();
    toast(`${r.updated} product(s) deleted`);
    refresh();
  } catch (err) { toast(err.message, "error"); }
}

async function bulkStatus(status) {
  $("bulk-menu").classList.remove("show");
  try {
    const r = await api("/api/products/bulk", { method: "POST", json: { action: "status", ids: [...selected], status } });
    toast(`${r.updated} product(s) set to ${status}`);
    selected.clear();
    refresh();
  } catch (err) { toast(err.message, "error"); }
}

function exportCsv(ids) {
  const params = ids ? new URLSearchParams({ ids: ids.join(",") })
    : new URLSearchParams({ q: state.q, status: state.status, category_id: state.category_id });
  window.location.href = `/api/products/export.csv?${params}`;
}

// ---------- add / edit product ----------
function setPreview(src) {
  $("img-preview").hidden = !src;
  $("dz-empty").hidden = !!src;
  if (src) $("img-preview").src = src;
  else $("img-preview").removeAttribute("src");
}

function chooseFile(file) {
  if (!file) return;
  if (!/^image\/(png|jpe?g|gif|webp)$/.test(file.type)) return showFormError("Image must be PNG, JPG, GIF or WEBP");
  if (file.size > 5 * 1024 * 1024) return showFormError("Image is too large (max 5 MB)");
  imageFile = file;
  $("image-url").value = "";
  setPreview(URL.createObjectURL(file));
  showFormError("");
}

function showFormError(msg) { $("form-error").textContent = msg; }

function updateMargin() {
  const cost = parseFloat($("f-cost").value), price = parseFloat($("f-price").value);
  if (price > 0 && cost >= 0) {
    const profit = price - cost;
    $("margin").innerHTML = `Profit per unit: <b class="${profit >= 0 ? "up" : "down"}">${fmtMoney(profit)}</b> · Margin ${(profit / price * 100).toFixed(1)}%`;
  } else {
    $("margin").textContent = "";
  }
}

function openProductModal(p = null) {
  editing = p;
  imageFile = null;
  $("product-form").reset();
  $("image-file").value = "";
  showFormError("");
  document.querySelectorAll("#product-form .invalid").forEach((el) => el.classList.remove("invalid"));
  $("product-modal-title").textContent = p ? `Edit product · #${p.sku}` : "Add product";
  $("f-name").value = p ? p.name : "";
  $("f-sku").value = p ? p.sku : "";
  $("f-category-id").value = p && p.category_id ? p.category_id : "";
  $("f-cost").value = p ? p.cost_price : "";
  $("f-price").value = p ? p.price : "";
  $("f-status").value = p ? p.status : "Published";
  $("f-desc").value = p ? p.description : "";
  $("image-url").value = p ? p.image : "";
  setPreview(p ? p.image : "");
  // stock: set on create; afterwards changed only through "Manage stock" (keeps a history)
  $("stock-field").hidden = !!p;
  $("stock-readonly").hidden = !p;
  if (p) $("current-stock").textContent = fmtNumber(p.stock);
  updateMargin();
  openModal("product-modal");
  setTimeout(() => $("f-name").focus(), 50);
}

async function saveProduct(e) {
  e.preventDefault();
  const name = $("f-name").value.trim();
  const price = parseFloat($("f-price").value);
  $("f-name").classList.toggle("invalid", !name);
  $("f-price").classList.toggle("invalid", !(price > 0));
  if (!name) return showFormError("Product name is required");
  if (!(price > 0)) return showFormError("Sell price must be greater than 0");

  const form = new FormData();
  form.append("name", name);
  form.append("sku", $("f-sku").value.trim());
  form.append("category_id", $("f-category-id").value);
  form.append("cost_price", $("f-cost").value || "0");
  form.append("price", $("f-price").value);
  form.append("status", $("f-status").value);
  form.append("description", $("f-desc").value);
  if (!editing) form.append("stock", $("f-stock").value || "0");
  if (imageFile) form.append("image", imageFile);
  else form.append("image_url", $("image-url").value.trim());

  $("save-btn").disabled = true;
  try {
    const saved = editing
      ? await api(`/api/products/${editing.id}`, { method: "PUT", form })
      : await api("/api/products", { method: "POST", form });
    closeModal("product-modal");
    toast(editing ? `"${saved.name}" updated` : `"${saved.name}" added`);
    if (!editing) { state.page = 1; state.sort = "newest"; $("f-sort").value = "newest"; }
    refresh();
    safe(loadCategories);
  } catch (err) {
    showFormError(err.message);
  } finally {
    $("save-btn").disabled = false;
  }
}

async function deleteProduct(p) {
  if (!(await confirmDialog(`Delete "${p.name}"?`, "This permanently removes the product and its image. Past orders are kept."))) return;
  try {
    await api(`/api/products/${p.id}`, { method: "DELETE" });
    selected.delete(p.id);
    toast(`"${p.name}" deleted`);
    refresh();
    safe(loadCategories);
  } catch (err) { toast(err.message, "error"); }
}

// ---------- stock ----------
async function openStockModal(p) {
  stockProduct = p;
  stockMode = "add";
  $("stock-form").reset();
  $("s-qty").value = 1;
  $("stock-error").textContent = "";
  document.querySelectorAll("#stock-mode button").forEach((b) => b.classList.toggle("active", b.dataset.mode === "add"));
  renderStockProduct();
  updateStockPreview();
  openModal("stock-modal");
  $("stock-history").innerHTML = '<li class="muted">Loading…</li>';
  safe(async () => {
    const rows = await api(`/api/products/${p.id}/stock`);
    $("stock-history").innerHTML = rows.length ? rows.map((r) => `
      <li><span class="chg ${r.change > 0 ? "up" : "down"}">${r.change > 0 ? "+" : ""}${r.change}</span>
          <span style="flex:1">${escapeHtml(r.reason)}</span>
          <span class="muted">→ ${r.stock_after} · ${fmtDate(r.created_at)}</span></li>`).join("")
      : '<li class="muted">No stock changes recorded yet</li>';
  }, $("stock-history"));
}

function renderStockProduct() {
  const p = stockProduct;
  $("stock-product").innerHTML = `
    <div class="prod-img">${productImg(p)}</div>
    <div style="flex:1"><div class="prod-name">${escapeHtml(p.name)}</div><div class="sub">#${escapeHtml(p.sku)}</div></div>
    <div style="text-align:right"><div class="sub">In stock</div><b style="font-size:20px">${fmtNumber(p.stock)}</b></div>`;
}

function updateStockPreview() {
  const qty = parseInt($("s-qty").value, 10);
  const cur = stockProduct.stock;
  if (isNaN(qty) || qty < 0) { $("stock-preview").textContent = "Enter a quantity"; return; }
  const next = stockMode === "add" ? cur + qty : stockMode === "remove" ? cur - qty : qty;
  $("stock-preview").innerHTML = next < 0
    ? `<span class="down">Cannot remove more than ${cur}</span>`
    : `New stock: <b>${fmtNumber(cur)} → ${fmtNumber(next)}</b>`;
}

async function saveStock(e) {
  e.preventDefault();
  const quantity = parseInt($("s-qty").value, 10);
  if (isNaN(quantity) || quantity < 0) { $("stock-error").textContent = "Quantity must be 0 or more"; return; }
  try {
    const p = await api(`/api/products/${stockProduct.id}/stock`, {
      method: "PATCH", json: { mode: stockMode, quantity, reason: $("s-reason").value },
    });
    closeModal("stock-modal");
    toast(`Stock for "${p.name}" is now ${fmtNumber(p.stock)}`);
    if (editing && editing.id === p.id) { editing = p; $("current-stock").textContent = fmtNumber(p.stock); }
    refresh();
  } catch (err) {
    $("stock-error").textContent = err.message;
  }
}

// ---------- categories modal ----------
async function addCategory(e) {
  e.preventDefault();
  try {
    const c = await api("/api/categories", { method: "POST", json: { name: $("cat-name").value, description: $("cat-desc").value } });
    $("cat-form").reset();
    $("cat-error").textContent = "";
    toast(`Category "${c.name}" added`);
    await loadCategories();
  } catch (err) { $("cat-error").textContent = err.message; }
}

function editCategoryRow(li) {
  const c = categories.find((x) => x.id === Number(li.dataset.id));
  li.innerHTML = `
    <div class="cat-edit">
      <input class="ce-name" value="${escapeHtml(c.name)}" maxlength="60">
      <input class="ce-desc" value="${escapeHtml(c.description)}" maxlength="200" placeholder="Description">
    </div>
    <div class="row-actions">
      <button data-act="save" title="Save"><i class="fa-solid fa-check"></i></button>
      <button data-act="cancel" title="Cancel"><i class="fa-solid fa-xmark"></i></button>
    </div>`;
  li.querySelector(".ce-name").focus();
}

async function onCategoryClick(e) {
  const filter = e.target.closest("[data-filter]");
  if (filter) {
    state.category_id = filter.dataset.filter;
    $("f-category").value = filter.dataset.filter;
    state.page = 1;
    closeModal("cat-modal");
    return safe(loadProducts, $("p-body"));
  }
  const btn = e.target.closest("button[data-act]");
  if (!btn) return;
  const li = btn.closest("li");
  const c = categories.find((x) => x.id === Number(li.dataset.id));
  const act = btn.dataset.act;
  try {
    if (act === "edit") return editCategoryRow(li);
    if (act === "cancel") return renderCategoryList();
    if (act === "save") {
      await api(`/api/categories/${c.id}`, { method: "PUT", json: {
        name: li.querySelector(".ce-name").value, description: li.querySelector(".ce-desc").value } });
      toast("Category updated");
    }
    if (act === "delete") {
      const msg = c.product_count
        ? `${c.product_count} product(s) in this category will become "Uncategorized". The products are not deleted.`
        : "This category has no products.";
      if (!(await confirmDialog(`Delete category "${c.name}"?`, msg))) return;
      await api(`/api/categories/${c.id}`, { method: "DELETE" });
      if (state.category_id === String(c.id)) state.category_id = "";
      toast(`Category "${c.name}" deleted`);
    }
    $("cat-error").textContent = "";
    await loadCategories();
    refresh();
  } catch (err) { $("cat-error").textContent = err.message; }
}

// ---------- events ----------
function debounce(fn, ms = 300) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

function setSearch(value) {
  state.q = value.trim();
  state.page = 1;
  $("q").value = value;
  $("top-search").value = value;
  safe(loadProducts, $("p-body"));
}

function bindEvents() {
  const search = debounce(setSearch);
  $("q").addEventListener("input", (e) => search(e.target.value));
  $("top-search").addEventListener("input", (e) => search(e.target.value));
  $("f-category").addEventListener("change", (e) => { state.category_id = e.target.value; state.page = 1; safe(loadProducts, $("p-body")); });
  $("f-sort").addEventListener("change", (e) => { state.sort = e.target.value; state.page = 1; safe(loadProducts, $("p-body")); });
  $("per-page").addEventListener("change", (e) => { state.per_page = Number(e.target.value); state.page = 1; safe(loadProducts, $("p-body")); });

  const goTab = (tab) => { state.status = tab; state.page = 1; safe(loadProducts, $("p-body")); };
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) goTab(b.dataset.tab); });
  $("p-cards").addEventListener("click", (e) => {
    const c = e.target.closest("[data-tab]");
    if (c) { goTab(c.dataset.tab); $("tabs").scrollIntoView({ behavior: "smooth", block: "center" }); }
  });
  $("pages").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-page]");
    if (b && !b.disabled) { state.page = Number(b.dataset.page); safe(loadProducts, $("p-body")); }
  });

  // table: checkboxes + row buttons
  $("p-body").addEventListener("change", (e) => {
    if (!e.target.classList.contains("row-check")) return;
    toggleRow(Number(e.target.closest("tr").dataset.id), e.target.checked);
    $("check-all").checked = Object.keys(rowsById).every((id) => selected.has(Number(id)));
    updateBulkBar();
  });
  $("check-all").addEventListener("change", (e) => {
    Object.keys(rowsById).forEach((id) => toggleRow(Number(id), e.target.checked));
    updateBulkBar();
  });
  $("p-body").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-act]");
    if (!btn) return;
    const p = rowsById[btn.closest("tr").dataset.id];
    if (btn.dataset.act === "edit") openProductModal(p);
    if (btn.dataset.act === "stock") openStockModal(p);
    if (btn.dataset.act === "delete") deleteProduct(p);
  });

  // header buttons
  $("btn-add").addEventListener("click", () => openProductModal());
  $("btn-export").addEventListener("click", () => exportCsv());
  $("btn-categories").addEventListener("click", () => { $("cat-error").textContent = ""; openModal("cat-modal"); });

  // bulk bar
  $("bulk-export").addEventListener("click", () => exportCsv([...selected]));
  $("bulk-delete").addEventListener("click", bulkDelete);
  $("bulk-clear").addEventListener("click", () => { selected.clear(); safe(loadProducts, $("p-body")); });
  $("bulk-status-btn").addEventListener("click", (e) => { e.stopPropagation(); $("bulk-menu").classList.toggle("show"); });
  $("bulk-menu").addEventListener("click", (e) => { const a = e.target.closest("[data-status]"); if (a) bulkStatus(a.dataset.status); });
  document.addEventListener("click", (e) => { if (!e.target.closest(".bulk-status")) $("bulk-menu").classList.remove("show"); });

  // product form + image upload
  $("product-form").addEventListener("submit", saveProduct);
  $("f-cost").addEventListener("input", updateMargin);
  $("f-price").addEventListener("input", updateMargin);
  $("dropzone").addEventListener("click", () => $("image-file").click());
  $("dropzone").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("image-file").click(); } });
  $("img-change").addEventListener("click", () => $("image-file").click());
  $("image-file").addEventListener("change", (e) => chooseFile(e.target.files[0]));
  ["dragenter", "dragover"].forEach((ev) => $("dropzone").addEventListener(ev, (e) => { e.preventDefault(); $("dropzone").classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => $("dropzone").addEventListener(ev, (e) => { e.preventDefault(); $("dropzone").classList.remove("drag"); }));
  $("dropzone").addEventListener("drop", (e) => chooseFile(e.dataTransfer.files[0]));
  $("img-remove").addEventListener("click", () => { imageFile = null; $("image-file").value = ""; $("image-url").value = ""; setPreview(""); });
  $("image-url").addEventListener("input", debounce((e) => { imageFile = null; setPreview(e.target.value.trim()); }, 400));
  $("img-preview").addEventListener("error", () => { if ($("img-preview").getAttribute("src")) { setPreview(""); showFormError("That image could not be loaded"); } });
  $("edit-adjust-stock").addEventListener("click", () => openStockModal(editing));

  // stock form
  $("stock-form").addEventListener("submit", saveStock);
  $("s-qty").addEventListener("input", updateStockPreview);
  $("stock-mode").addEventListener("click", (e) => {
    const b = e.target.closest("[data-mode]");
    if (!b) return;
    stockMode = b.dataset.mode;
    document.querySelectorAll("#stock-mode button").forEach((x) => x.classList.toggle("active", x === b));
    if (stockMode === "set") $("s-qty").value = stockProduct.stock;
    updateStockPreview();
  });

  // categories
  $("cat-form").addEventListener("submit", addCategory);
  $("cat-list").addEventListener("click", onCategoryClick);

  // confirm + closing modals
  $("confirm-ok").addEventListener("click", () => closeConfirm(true));
  $("confirm-cancel").addEventListener("click", () => closeConfirm(false));
  document.querySelectorAll(".modal").forEach((m) => {
    m.addEventListener("click", (e) => {
      if (e.target === m || e.target.closest("[data-close]")) {
        m.id === "confirm-modal" ? closeConfirm(false) : closeModal(m.id);
      }
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if ($("confirm-modal").classList.contains("show")) return closeConfirm(false);
    const top = [...document.querySelectorAll(".modal.show")].pop();
    if (top) closeModal(top.id);
  });
}

// ---------- start ----------
document.addEventListener("DOMContentLoaded", async () => {
  initShell();  // sidebar + top bar (common.js)
  bindEvents();

  // links from the sidebar: /products?action=add | categories, ?q=...
  const params = new URLSearchParams(location.search);
  if (params.get("q")) { state.q = params.get("q"); $("q").value = state.q; $("top-search").value = state.q; }

  await safe(loadCategories);
  refresh();
  if (params.get("action") === "add") openProductModal();
  if (params.get("action") === "categories") openModal("cat-modal");
});
