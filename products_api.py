"""
products_api.py - Product Management API (Flask Blueprint).

Products
    GET    /api/products                 list (search, filter, sort, pagination)
    GET    /api/products/summary         numbers for the 4 cards on the Products page
    GET    /api/products/<id>            one product
    POST   /api/products                 add product      (multipart form, optional image file)
    PUT    /api/products/<id>            edit product     (multipart form, optional image file)
    DELETE /api/products/<id>            delete product
    DELETE /api/products/<id>/image      remove product image
    POST   /api/products/bulk            bulk delete / change status   {action, ids, status}
    GET    /api/products/export.csv      download CSV (?ids=1,2,3 or current filters)

Stock
    PATCH  /api/products/<id>/stock      {mode: add|remove|set, quantity, reason}
    GET    /api/products/<id>/stock      stock history

Categories
    GET    /api/categories               list with product counts
    POST   /api/categories               {name, description}
    PUT    /api/categories/<id>          {name, description}
    DELETE /api/categories/<id>          products in it become "Uncategorized"
"""
import csv
import io
import os
import sqlite3
import uuid
from datetime import datetime

from flask import Blueprint, Response, current_app, jsonify, request

from database import get_connection

bp = Blueprint("products", __name__)

FMT = "%Y-%m-%d %H:%M:%S"
STATUSES = ("Published", "Draft", "Inactive", "Archived")
LOW_STOCK = 10                     # stock below this (and > 0) counts as "low stock"
ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "webp"}
UPLOAD_URL = "/static/uploads/"

SORTS = {
    "newest": "p.created_at DESC, p.id DESC",
    "oldest": "p.created_at ASC, p.id ASC",
    "name": "p.name COLLATE NOCASE ASC",
    "price_asc": "p.price ASC",
    "price_desc": "p.price DESC",
    "stock_asc": "p.stock ASC",
    "stock_desc": "p.stock DESC",
}

PRODUCT_SELECT = """
    SELECT p.id, p.sku, p.name, p.category_id, COALESCE(c.name, 'Uncategorized') AS category,
           p.cost_price, p.price, p.stock, p.status, p.description, p.image,
           p.created_at, p.updated_at
    FROM products p LEFT JOIN categories c ON c.id = p.category_id
"""


# ---------- helpers ----------
class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


@bp.errorhandler(ApiError)
def handle_api_error(e):
    return jsonify({"error": e.message}), e.status


def now():
    return datetime.now().strftime(FMT)


def db():
    return get_connection()


def fetch_product(conn, product_id):
    row = conn.execute(PRODUCT_SELECT + " WHERE p.id = ?", (product_id,)).fetchone()
    if not row:
        raise ApiError("Product not found", 404)
    return dict(row)


def upload_dir():
    path = os.path.join(current_app.static_folder, "uploads")
    os.makedirs(path, exist_ok=True)
    return path


def save_image(file):
    """Save an uploaded image into static/uploads and return its URL."""
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXT or not (file.mimetype or "").startswith("image/"):
        raise ApiError("Image must be PNG, JPG, GIF or WEBP")
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(upload_dir(), name))
    return UPLOAD_URL + name


def delete_uploaded(url):
    """Delete an image file only if it is one we uploaded (not an external URL)."""
    if url and url.startswith(UPLOAD_URL):
        path = os.path.join(upload_dir(), os.path.basename(url))
        if os.path.exists(path):
            os.remove(path)


def to_number(value, field, kind=float, minimum=0):
    try:
        n = kind(value)
    except (TypeError, ValueError):
        raise ApiError(f"{field} must be a {'whole ' if kind is int else ''}number")
    if n < minimum:
        raise ApiError(f"{field} must be at least {minimum}")
    return n


def read_product_form(conn, existing=None):
    """Validate the add/edit form. `existing` = current product when editing."""
    f = request.form
    e = existing or {}

    name = f.get("name", e.get("name", "")).strip()
    if not name:
        raise ApiError("Product name is required")
    if len(name) > 120:
        raise ApiError("Product name is too long (max 120 characters)")

    sku = f.get("sku", e.get("sku", "")).strip().upper()
    if not sku:
        sku = "KMI" + uuid.uuid4().hex[:6].upper()
    clash = conn.execute("SELECT id FROM products WHERE sku = ? AND id != ?", (sku, e.get("id", 0))).fetchone()
    if clash:
        raise ApiError(f"SKU {sku} is already used by another product")

    category_id = f.get("category_id", e.get("category_id"))
    category_id = int(category_id) if str(category_id or "").isdigit() else None
    if category_id and not conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
        raise ApiError("Category does not exist")

    price = to_number(f.get("price", e.get("price")), "Sell price")
    if price <= 0:
        raise ApiError("Sell price must be greater than 0")
    cost_price = to_number(f.get("cost_price", e.get("cost_price", 0)) or 0, "Cost price")
    status = f.get("status", e.get("status", "Draft"))
    if status not in STATUSES:
        raise ApiError("Invalid status")

    data = {
        "sku": sku, "name": name, "category_id": category_id,
        "cost_price": round(cost_price, 2), "price": round(price, 2), "status": status,
        "description": f.get("description", e.get("description", "")).strip()[:2000],
    }
    if existing is None:  # stock is only set on create; afterwards use the stock endpoint
        data["stock"] = to_number(f.get("stock", 0) or 0, "Stock", int)
    return data


def log_stock(conn, product_id, change, stock_after, reason):
    conn.execute("""INSERT INTO stock_movements (product_id, change, stock_after, reason, created_at)
                    VALUES (?,?,?,?,?)""", (product_id, change, stock_after, reason, now()))


def build_filters(args):
    """WHERE clause for list + export, from ?q=&status=&category_id="""
    where, params = [], []
    q = args.get("q", "").strip()
    if q:
        where.append("(p.name LIKE ? OR p.sku LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    cat = args.get("category_id", "")
    if cat == "none":
        where.append("p.category_id IS NULL")
    elif cat.isdigit():
        where.append("p.category_id = ?")
        params.append(int(cat))
    return where, params


STATUS_FILTERS = {
    "Published": "p.status = 'Published'",
    "Draft": "p.status = 'Draft'",
    "Inactive": "p.status = 'Inactive'",
    "Archived": "p.status = 'Archived'",
    "low_stock": f"p.stock > 0 AND p.stock < {LOW_STOCK} AND p.status != 'Archived'",
    "out_of_stock": "p.stock = 0 AND p.status != 'Archived'",
}


# ---------- products ----------
@bp.route("/api/products")
def list_products():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 10, type=int), 5), 100)
    sort = SORTS.get(request.args.get("sort", "newest"), SORTS["newest"])
    status = request.args.get("status", "all")

    where, params = build_filters(request.args)
    conn = db()

    # count per tab (with search/category applied) so the tabs can show numbers
    base_where = " AND ".join(where) or "1=1"
    counts = {"all": conn.execute(f"SELECT COUNT(*) FROM products p WHERE {base_where}", params).fetchone()[0]}
    for key, cond in STATUS_FILTERS.items():
        counts[key] = conn.execute(f"SELECT COUNT(*) FROM products p WHERE {base_where} AND {cond}",
                                   params).fetchone()[0]

    if status in STATUS_FILTERS:
        where.append(STATUS_FILTERS[status])
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM products p {where_sql}", params).fetchone()[0]
    rows = conn.execute(f"{PRODUCT_SELECT} {where_sql} ORDER BY {sort} LIMIT ? OFFSET ?",
                        params + [per_page, (page - 1) * per_page]).fetchall()
    conn.close()
    return jsonify({
        "items": [dict(r) for r in rows], "total": total, "page": page, "per_page": per_page,
        "pages": max((total + per_page - 1) // per_page, 1), "counts": counts, "low_stock_limit": LOW_STOCK,
    })


@bp.route("/api/products/summary")
def products_summary():
    conn = db()
    r = conn.execute(f"""
        SELECT COUNT(*) AS total,
               SUM(status = 'Published') AS published,
               SUM(CASE WHEN status != 'Archived' THEN stock ELSE 0 END) AS units,
               COALESCE(SUM(CASE WHEN status != 'Archived' THEN stock * cost_price END), 0) AS stock_value,
               SUM(stock > 0 AND stock < {LOW_STOCK} AND status != 'Archived') AS low_stock,
               SUM(stock = 0 AND status != 'Archived') AS out_of_stock,
               SUM(created_at >= datetime('now', 'localtime', '-7 days')) AS new_7d
        FROM products""").fetchone()
    categories = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    conn.close()
    data = dict(r)
    data["stock_value"] = round(data["stock_value"], 2)
    data["categories"] = categories
    return jsonify(data)


@bp.route("/api/products/<int:product_id>")
def get_product(product_id):
    conn = db()
    product = fetch_product(conn, product_id)
    conn.close()
    return jsonify(product)


@bp.route("/api/products", methods=["POST"])
def create_product():
    conn = db()
    data = read_product_form(conn)
    file = request.files.get("image")
    data["image"] = save_image(file) if file and file.filename else request.form.get("image_url", "").strip()
    data["created_at"] = data["updated_at"] = now()

    cols = ", ".join(data)
    cur = conn.execute(f"INSERT INTO products ({cols}) VALUES ({', '.join('?' * len(data))})", list(data.values()))
    if data["stock"]:
        log_stock(conn, cur.lastrowid, data["stock"], data["stock"], "Initial stock")
    conn.commit()
    product = fetch_product(conn, cur.lastrowid)
    conn.close()
    return jsonify(product), 201


@bp.route("/api/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    conn = db()
    existing = fetch_product(conn, product_id)
    data = read_product_form(conn, existing)

    file = request.files.get("image")
    if file and file.filename:  # new image uploaded: replace the old one
        data["image"] = save_image(file)
        delete_uploaded(existing["image"])
    elif "image_url" in request.form and request.form["image_url"].strip() != existing["image"]:
        data["image"] = request.form["image_url"].strip()
        delete_uploaded(existing["image"])
    data["updated_at"] = now()

    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE products SET {sets} WHERE id = ?", list(data.values()) + [product_id])
    conn.commit()
    product = fetch_product(conn, product_id)
    conn.close()
    return jsonify(product)


@bp.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    conn = db()
    product = fetch_product(conn, product_id)
    conn.execute("DELETE FROM stock_movements WHERE product_id = ?", (product_id,))
    conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
    conn.commit()
    conn.close()
    delete_uploaded(product["image"])
    return jsonify({"deleted": product_id, "name": product["name"]})


@bp.route("/api/products/<int:product_id>/image", methods=["DELETE"])
def delete_product_image(product_id):
    conn = db()
    product = fetch_product(conn, product_id)
    conn.execute("UPDATE products SET image = '', updated_at = ? WHERE id = ?", (now(), product_id))
    conn.commit()
    conn.close()
    delete_uploaded(product["image"])
    return jsonify({"ok": True})


@bp.route("/api/products/bulk", methods=["POST"])
def bulk_action():
    body = request.get_json(silent=True) or {}
    ids = [int(i) for i in body.get("ids", []) if str(i).isdigit()]
    if not ids:
        raise ApiError("No products selected")
    marks = ",".join("?" * len(ids))
    conn = db()
    if body.get("action") == "delete":
        images = [r[0] for r in conn.execute(f"SELECT image FROM products WHERE id IN ({marks})", ids)]
        conn.execute(f"DELETE FROM stock_movements WHERE product_id IN ({marks})", ids)
        n = conn.execute(f"DELETE FROM products WHERE id IN ({marks})", ids).rowcount
        conn.commit()
        for url in images:
            delete_uploaded(url)
    elif body.get("action") == "status":
        if body.get("status") not in STATUSES:
            raise ApiError("Invalid status")
        n = conn.execute(f"UPDATE products SET status = ?, updated_at = ? WHERE id IN ({marks})",
                         [body["status"], now()] + ids).rowcount
        conn.commit()
    else:
        raise ApiError("Unknown action")
    conn.close()
    return jsonify({"updated": n})


@bp.route("/api/products/export.csv")
def export_csv():
    ids = [int(i) for i in request.args.get("ids", "").split(",") if i.strip().isdigit()]
    conn = db()
    if ids:
        rows = conn.execute(f"{PRODUCT_SELECT} WHERE p.id IN ({','.join('?' * len(ids))}) ORDER BY p.id", ids)
    else:
        where, params = build_filters(request.args)
        status = request.args.get("status", "all")
        if status in STATUS_FILTERS:
            where.append(STATUS_FILTERS[status])
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        rows = conn.execute(f"{PRODUCT_SELECT} {where_sql} ORDER BY p.id", params)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["ID", "SKU", "Name", "Category", "Cost Price", "Sell Price", "Stock", "Status", "Created"])
    for r in rows:
        w.writerow([r["id"], r["sku"], r["name"], r["category"], r["cost_price"], r["price"],
                    r["stock"], r["status"], r["created_at"]])
    conn.close()
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=products.csv"})


# ---------- stock ----------
@bp.route("/api/products/<int:product_id>/stock", methods=["PATCH"])
def update_stock(product_id):
    body = request.get_json(silent=True) or {}
    mode = body.get("mode")
    qty = to_number(body.get("quantity"), "Quantity", int)
    reason = (body.get("reason") or "").strip()[:100]

    conn = db()
    product = fetch_product(conn, product_id)
    old = product["stock"]
    if mode == "add":
        new = old + qty
    elif mode == "remove":
        if qty > old:
            raise ApiError(f"Cannot remove {qty}: only {old} in stock")
        new = old - qty
    elif mode == "set":
        new = qty
    else:
        raise ApiError("mode must be add, remove or set")
    if new == old:
        raise ApiError("Stock did not change")

    default_reason = {"add": "Stock received", "remove": "Stock removed", "set": "Stock count corrected"}[mode]
    conn.execute("UPDATE products SET stock = ?, updated_at = ? WHERE id = ?", (new, now(), product_id))
    log_stock(conn, product_id, new - old, new, reason or default_reason)
    conn.commit()
    product = fetch_product(conn, product_id)
    conn.close()
    return jsonify(product)


@bp.route("/api/products/<int:product_id>/stock")
def stock_history(product_id):
    conn = db()
    fetch_product(conn, product_id)
    rows = conn.execute("""SELECT change, stock_after, reason, created_at FROM stock_movements
                           WHERE product_id = ? ORDER BY id DESC LIMIT 20""", (product_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# ---------- categories ----------
def read_category(conn, category_id=0):
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        raise ApiError("Category name is required")
    if len(name) > 60:
        raise ApiError("Category name is too long (max 60 characters)")
    if conn.execute("SELECT 1 FROM categories WHERE name = ? COLLATE NOCASE AND id != ?",
                    (name, category_id)).fetchone():
        raise ApiError(f'Category "{name}" already exists')
    return name, (body.get("description") or "").strip()[:200]


@bp.route("/api/categories")
def list_categories():
    conn = db()
    rows = conn.execute("""SELECT c.id, c.name, c.description, COUNT(p.id) AS product_count
                           FROM categories c LEFT JOIN products p ON p.category_id = c.id
                           GROUP BY c.id ORDER BY c.name COLLATE NOCASE""").fetchall()
    uncategorized = conn.execute("SELECT COUNT(*) FROM products WHERE category_id IS NULL").fetchone()[0]
    conn.close()
    return jsonify({"items": [dict(r) for r in rows], "uncategorized": uncategorized})


@bp.route("/api/categories", methods=["POST"])
def create_category():
    conn = db()
    name, desc = read_category(conn)
    cur = conn.execute("INSERT INTO categories (name, description) VALUES (?, ?)", (name, desc))
    conn.commit()
    conn.close()
    return jsonify({"id": cur.lastrowid, "name": name, "description": desc, "product_count": 0}), 201


@bp.route("/api/categories/<int:category_id>", methods=["PUT"])
def update_category(category_id):
    conn = db()
    if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
        raise ApiError("Category not found", 404)
    name, desc = read_category(conn, category_id)
    conn.execute("UPDATE categories SET name = ?, description = ? WHERE id = ?", (name, desc, category_id))
    conn.commit()
    conn.close()
    return jsonify({"id": category_id, "name": name, "description": desc})


@bp.route("/api/categories/<int:category_id>", methods=["DELETE"])
def delete_category(category_id):
    conn = db()
    if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
        raise ApiError("Category not found", 404)
    moved = conn.execute("UPDATE products SET category_id = NULL WHERE category_id = ?", (category_id,)).rowcount
    conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": category_id, "products_uncategorized": moved})


@bp.app_errorhandler(413)
def too_large(_):
    return jsonify({"error": "Image is too large (max 5 MB)"}), 413


@bp.app_errorhandler(sqlite3.IntegrityError)
def integrity_error(e):
    return jsonify({"error": f"Database rule failed: {e}"}), 400
