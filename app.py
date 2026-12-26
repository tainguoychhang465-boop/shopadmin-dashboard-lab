"""
app.py - Flask server for the ShopAdmin dashboard.

Every number on the dashboard comes from these JSON API endpoints:

    GET /api/admin                      admin profile + unread notifications
    GET /api/menu                       sidebar menu (Orders badge = pending orders)
    GET /api/stats?days=30              4 KPI cards with % change vs previous period
    GET /api/sales-overview?days=30     daily revenue: this period vs previous period
    GET /api/order-status?days=30       order counts/percentages by status
    GET /api/recent-orders?limit=5      latest orders
    GET /api/top-products?days=30&limit=4   best sellers by quantity
    GET /api/search?q=text              search products and orders

Product management endpoints (add/edit/delete/upload/categories/stock) are in products_api.py.

Run:  python app.py   then open http://127.0.0.1:8000
"""
from datetime import datetime, timedelta

from flask import Flask, jsonify, request, send_from_directory

from database import create_database, get_connection
from products_api import bp as products_bp

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # max upload size: 5 MB
app.register_blueprint(products_bp)
FMT = "%Y-%m-%d %H:%M:%S"
ALLOWED_DAYS = (7, 14, 30)


# ---------- helpers ----------
def query(sql, params=(), one=False):
    conn = get_connection()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    if one:
        return dict(rows[0]) if rows else None
    return [dict(r) for r in rows]


def get_days():
    """Read ?days= from the URL, default 30, only allow known values."""
    try:
        days = int(request.args.get("days", 30))
    except ValueError:
        days = 30
    return days if days in ALLOWED_DAYS else 30


def period_bounds(days):
    """Return (prev_start, start, end) as strings: current = [start, end), previous = [prev_start, start)."""
    end = datetime.now()
    start = end - timedelta(days=days)
    prev_start = start - timedelta(days=days)
    return prev_start.strftime(FMT), start.strftime(FMT), end.strftime(FMT)


def pct_change(current, previous):
    if not previous:
        return None
    return round((current - previous) / previous * 100, 1)


# ---------- pages ----------
@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/products")
def products_page():
    return send_from_directory(app.static_folder, "products.html")


# ---------- API ----------
@app.route("/api/admin")
def api_admin():
    admin = query("SELECT id, name, email, role FROM admins LIMIT 1", one=True)
    notes = query("SELECT id, message, created_at FROM notifications WHERE is_read = 0 ORDER BY created_at DESC")
    admin["notifications"] = notes
    admin["unread_count"] = len(notes)
    return jsonify(admin)


@app.route("/api/menu")
def api_menu():
    pending = query("SELECT COUNT(*) AS n FROM orders WHERE status = 'Pending' AND created_at >= ?",
                    ((datetime.now() - timedelta(days=1)).strftime(FMT),), one=True)["n"]
    menu = [
        {"key": "dashboard", "label": "Dashboard", "icon": "fa-house", "href": "/"},
        {"key": "products", "label": "Products", "icon": "fa-cube", "children": [
            {"label": "All Products", "href": "/products"},
            {"label": "Add Product", "href": "/products?action=add"}]},
        {"key": "categories", "label": "Categories", "icon": "fa-folder", "href": "/products?action=categories"},
        {"key": "orders", "label": "Orders", "icon": "fa-cart-shopping", "badge": pending},
        {"key": "customers", "label": "Customers", "icon": "fa-user-group"},
        {"key": "reviews", "label": "Reviews", "icon": "fa-star"},
        {"key": "reports", "label": "Reports", "icon": "fa-chart-simple", "children": [
            {"label": "Sales", "href": "#"}, {"label": "Customers", "href": "#"}]},
        {"key": "settings", "label": "Settings", "icon": "fa-gear", "children": [
            {"label": "General", "href": "#"}, {"label": "Payments", "href": "#"}]},
        {"key": "logout", "label": "Logout", "icon": "fa-right-from-bracket"},
    ]
    return jsonify(menu)


@app.route("/api/stats")
def api_stats():
    days = get_days()
    prev_start, start, end = period_bounds(days)

    def orders_between(a, b):
        return query("""SELECT COUNT(*) AS n,
                               COALESCE(SUM(CASE WHEN status != 'Cancelled' THEN total END), 0) AS revenue
                        FROM orders WHERE created_at >= ? AND created_at < ?""", (a, b), one=True)

    cur, prev = orders_between(start, end), orders_between(prev_start, start)

    def total_and_growth(table):
        total = query(f"SELECT COUNT(*) AS n FROM {table}", one=True)["n"]
        before = query(f"SELECT COUNT(*) AS n FROM {table} WHERE created_at < ?", (start,), one=True)["n"]
        return total, pct_change(total, before)

    customers, customers_chg = total_and_growth("customers")
    products, products_chg = total_and_growth("products")

    return jsonify({
        "days": days,
        "cards": [
            {"key": "orders", "label": "Total Orders", "value": cur["n"],
             "change": pct_change(cur["n"], prev["n"]), "format": "number"},
            {"key": "revenue", "label": "Total Revenue", "value": round(cur["revenue"], 2),
             "change": pct_change(cur["revenue"], prev["revenue"]), "format": "currency"},
            {"key": "customers", "label": "Total Customers", "value": customers,
             "change": customers_chg, "format": "number"},
            {"key": "products", "label": "Total Products", "value": products,
             "change": products_chg, "format": "number"},
        ],
    })


@app.route("/api/sales-overview")
def api_sales_overview():
    days = get_days()
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    def daily(first_day):
        rows = query("""SELECT DATE(created_at) AS d, SUM(total) AS revenue FROM orders
                        WHERE status != 'Cancelled' AND created_at >= ? AND created_at < ?
                        GROUP BY DATE(created_at)""",
                     (first_day.strftime(FMT), (first_day + timedelta(days=days)).strftime(FMT)))
        by_day = {r["d"]: r["revenue"] for r in rows}
        return [round(by_day.get((first_day + timedelta(days=i)).strftime("%Y-%m-%d"), 0), 2)
                for i in range(days)]

    this_start = today - timedelta(days=days - 1)
    last_start = this_start - timedelta(days=days)
    labels = [(this_start + timedelta(days=i)).strftime("%b %d") for i in range(days)]
    return jsonify({"days": days, "labels": labels,
                    "this_period": daily(this_start), "last_period": daily(last_start)})


@app.route("/api/order-status")
def api_order_status():
    days = get_days()
    _, start, end = period_bounds(days)
    rows = query("""SELECT status, COUNT(*) AS count FROM orders
                    WHERE created_at >= ? AND created_at < ? GROUP BY status""", (start, end))
    counts = {r["status"]: r["count"] for r in rows}
    total = sum(counts.values())
    statuses = [{"status": s, "count": counts.get(s, 0),
                 "percent": round(counts.get(s, 0) / total * 100, 1) if total else 0}
                for s in ("Completed", "Pending", "Cancelled")]
    return jsonify({"days": days, "total": total, "statuses": statuses})


@app.route("/api/recent-orders")
def api_recent_orders():
    limit = min(max(request.args.get("limit", 5, type=int), 1), 50)
    rows = query("""SELECT o.id, c.name AS customer, o.total, o.status, o.created_at
                    FROM orders o JOIN customers c ON c.id = o.customer_id
                    ORDER BY o.created_at DESC, o.id DESC LIMIT ?""", (limit,))
    return jsonify(rows)


@app.route("/api/orders/<int:order_id>")
def api_order_detail(order_id):
    order = query("""SELECT o.id, c.name AS customer, c.email, o.total, o.status, o.created_at
                     FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ?""",
                  (order_id,), one=True)
    if not order:
        return jsonify({"error": "Order not found"}), 404
    order["items"] = query("""SELECT COALESCE(p.name, 'Deleted product') AS name, COALESCE(p.image, '') AS image,
                                     i.quantity, i.unit_price FROM order_items i
                              LEFT JOIN products p ON p.id = i.product_id WHERE i.order_id = ?""", (order_id,))
    return jsonify(order)


@app.route("/api/top-products")
def api_top_products():
    days = get_days()
    limit = min(max(request.args.get("limit", 4, type=int), 1), 20)
    _, start, end = period_bounds(days)
    rows = query("""SELECT p.id, p.name, p.image, SUM(i.quantity) AS sold
                    FROM order_items i
                    JOIN orders o ON o.id = i.order_id
                    JOIN products p ON p.id = i.product_id
                    WHERE o.status != 'Cancelled' AND o.created_at >= ? AND o.created_at < ?
                    GROUP BY p.id ORDER BY sold DESC LIMIT ?""", (start, end, limit))
    return jsonify(rows)


@app.route("/api/search")
def api_search():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify({"products": [], "orders": []})
    like = f"%{q}%"
    products = query("SELECT id, name, image, price FROM products WHERE name LIKE ? LIMIT 5", (like,))
    orders = query("""SELECT o.id, c.name AS customer, o.total, o.status FROM orders o
                      JOIN customers c ON c.id = o.customer_id
                      WHERE CAST(o.id AS TEXT) LIKE ? OR c.name LIKE ?
                      ORDER BY o.created_at DESC LIMIT 5""", (like, like))
    return jsonify({"products": products, "orders": orders})


if __name__ == "__main__":
    create_database()  # builds shop.db on first run
    app.run(debug=True, port=8000)
