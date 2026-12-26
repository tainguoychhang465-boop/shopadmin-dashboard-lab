"""
database.py - Creates the SQLite database (shop.db) and fills it with sample data.

Tables: admins, categories, products, customers, orders, order_items, reviews
Run directly to rebuild:  python database.py
"""
import os
import random
import sqlite3
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "shop.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # rows behave like dicts
    return conn


SCHEMA = """
CREATE TABLE admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category_id INTEGER REFERENCES categories(id),
    cost_price REAL NOT NULL DEFAULT 0,      -- what the shop pays
    price REAL NOT NULL,                     -- sell price
    stock INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'Published'
        CHECK (status IN ('Published', 'Draft', 'Inactive', 'Archived')),
    description TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL CHECK (status IN ('Completed', 'Pending', 'Cancelled')),
    total REAL NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL
);
CREATE TABLE stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    change INTEGER NOT NULL,          -- +10 = received, -2 = removed
    stock_after INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    rating INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""

CATEGORIES = ["Input Devices", "Audio & Video", "Storage", "Monitors", "Laptop Accessories", "Cables & Hubs"]

# Real product photos from Wikimedia Commons (free license), served as 200px thumbnails
IMG = "https://commons.wikimedia.org/wiki/Special:FilePath/{}?width=200"

# name, category index, price, image file on Wikimedia Commons, popularity weight
PRODUCTS = [
    ("Wireless Mouse", 0, 19.99, "3-Tasten-Maus_Microsoft.jpg", 10),
    ("Mechanical Keyboard", 0, 69.00, "Keychron_K4_mechanical_keyboard.jpg", 9),
    ("Gaming Headset", 1, 49.00, "RGB_gaming_headset_on_desk_with_ambient_lighting.jpg", 8),
    ("HD Webcam 1080p", 1, 39.50, "Logicool_StreamCam_(cropped).jpg", 7),
    ("USB 3.0 Hub 4-Port", 5, 15.99, "USB_hub.jpg", 6),
    ("NVMe SSD 1TB", 2, 89.00, "NVMe_SSd.jpg", 5),
    ("27-inch LCD Monitor", 3, 179.00, "AOC_27B2H_LCD_MONITOR.jpg", 4),
    ("Aluminium Laptop Stand", 4, 29.00, "Laptop_stand.jpg", 4),
    ("Mouse Pad XL", 0, 9.99, "HP_mouse_and_mousepad_20060803.jpg", 3),
    ("USB Flash Drive 64GB", 2, 12.50, "SanDisk-Cruzer-USB-4GB-ThumbDrive.jpg", 3),
    ("USB Desktop Speakers", 1, 25.00, "Logitech-usb-speakers.jpg", 2),
    ("Laptop Cooling Pad", 4, 22.00, "Targus_Lap_Chill_Mat,_AWE55EU.JPG", 2),
]

BRANDS = ["Logitech", "Razer", "Kingston", "SanDisk", "Dell", "HP", "Anker", "Ugreen", "Redragon", "Asus"]

FIRST_NAMES = ["Sok", "Chan", "Heng", "Srey", "Vuthy", "Dara", "Sophea", "Pisey",
               "Rithy", "Bopha", "Kosal", "Mealea", "Visal", "Sreymom", "Panha"]
LAST_NAMES = ["Sopheak", "Pisey", "Dara", "Leak", "Angkor", "Chea", "Kim", "Lim",
              "Seng", "Touch", "Meas", "Phan", "Ouk", "Nhem", "Sun"]


def _schema_is_current():
    conn = sqlite3.connect(DB_PATH)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(products)")]
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    conn.close()
    return "stock" in cols and "stock_movements" in tables


def create_database(force=False):
    """Create shop.db with sample data. Skips if it already exists (unless force)."""
    if os.path.exists(DB_PATH):
        if not force and _schema_is_current():
            return
        os.remove(DB_PATH)

    random.seed(42)  # same data every time
    now = datetime.now().replace(second=0, microsecond=0)
    fmt = "%Y-%m-%d %H:%M:%S"

    conn = get_connection()
    cur = conn.cursor()
    cur.executescript(SCHEMA)

    cur.execute("INSERT INTO admins (name, email, role) VALUES (?, ?, ?)",
                ("Admin", "admin@shop.com", "Super Admin"))

    for i, msg in enumerate(["New order received", "Low stock: Gaming Headset",
                             "New review posted", "Weekly report ready"]):
        cur.execute("INSERT INTO notifications (message, is_read, created_at) VALUES (?, ?, ?)",
                    (msg, 1 if i == 3 else 0, (now - timedelta(hours=i * 3)).strftime(fmt)))

    for name in CATEGORIES:
        cur.execute("INSERT INTO categories (name, description) VALUES (?, ?)",
                    (name, f"{name} for computers and laptops"))

    # Products: the 12 featured ones + many catalog variants (brand + model) of the same types
    def add_product(sku, name, cat, price, image_url, created):
        stock = random.choices([0, random.randint(1, 9), random.randint(10, 500)], weights=[6, 10, 84])[0]
        status = random.choices(["Published", "Draft", "Inactive", "Archived"], weights=[80, 10, 6, 4])[0]
        cur.execute("""INSERT INTO products (sku, name, category_id, cost_price, price, stock, status,
                                             description, image, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (sku, name, cat + 1, round(price * random.uniform(0.55, 0.75), 2), price, stock, status,
                     f"{name} - quality computer accessory.", image_url,
                     created.strftime(fmt), created.strftime(fmt)))

    for i, (name, cat, price, image, _) in enumerate(PRODUCTS, start=1):
        created = now - timedelta(days=random.randint(60, 400))
        add_product(f"KMI{660000 + i}", name, cat, price, IMG.format(image), created)
    for i in range(1, 1845):
        days_ago = random.randint(0, 600) if i % 20 else random.randint(0, 30)
        created = now - timedelta(days=days_ago)
        base_name, cat, price, image, _ = random.choice(PRODUCTS)
        name = f"{random.choice(BRANDS)} {base_name} {random.choice('ABCKMSX')}{random.randint(100, 999)}"
        add_product(f"KMI{670000 + i}", name, cat, round(price * random.uniform(0.7, 1.6), 2),
                    IMG.format(image), created)
    # featured products are always on sale
    cur.execute("UPDATE products SET status = 'Published', stock = MAX(stock, 25) WHERE id <= ?", (len(PRODUCTS),))
    cur.execute("UPDATE products SET stock = 4 WHERE id = 3")  # Gaming Headset: low stock

    # Customers
    for i in range(900):
        name = f"{random.choice(FIRST_NAMES)} {random.choice(LAST_NAMES)}"
        days_ago = random.randint(0, 365) if i % 8 else random.randint(0, 30)
        cur.execute("INSERT INTO customers (name, email, created_at) VALUES (?,?,?)",
                    (name, f"{name.lower().replace(' ', '.')}{i}@mail.com",
                     (now - timedelta(days=days_ago)).strftime(fmt)))
    customer_count = 900

    # Orders over the last 60 days, sales growing toward today
    weights = [p[4] for p in PRODUCTS]
    order_id = 0
    statuses = ["Completed", "Pending", "Cancelled"]
    for day in range(60, 0, -1):
        date = now - timedelta(days=day)
        growth = 1.0 if day > 30 else 1.18
        n_orders = int(random.randint(30, 45) * growth)
        for _ in range(n_orders):
            order_id += 1
            created = date.replace(hour=random.randint(7, 22), minute=random.randint(0, 59))
            status = random.choices(statuses, weights=[62.5, 22.3, 15.2])[0]
            items = []
            for _ in range(random.choice([1, 1, 1, 2])):
                p_idx = random.choices(range(len(PRODUCTS)), weights=weights)[0]
                items.append((p_idx + 1, random.choice([1, 1, 2]), PRODUCTS[p_idx][2]))
            total = round(sum(q * price for _, q, price in items), 2)
            cur.execute("INSERT INTO orders (id, customer_id, status, total, created_at) VALUES (?,?,?,?,?)",
                        (order_id, random.randint(1, customer_count), status, total, created.strftime(fmt)))
            for pid, qty, price in items:
                cur.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (?,?,?,?)",
                            (order_id, pid, qty, price))

    # The 5 most recent orders (today), shown in "Recent Orders"
    # (customer, status, minutes ago, [(product index, qty), ...]) - totals come from the items
    recent = [("Vuthy Angkor", "Completed", 210, [(5, 1)]),
              ("Srey Leak", "Cancelled", 175, [(2, 1)]),
              ("Heng Dara", "Completed", 150, [(6, 1), (7, 1)]),
              ("Chan Pisey", "Pending", 105, [(3, 1), (8, 2)]),
              ("Sok Sopheak", "Completed", 80, [(1, 1), (0, 2)])]
    for name, status, minutes_ago, items in recent:
        order_id += 1
        cur.execute("INSERT INTO customers (name, email, created_at) VALUES (?,?,?)",
                    (name, name.lower().replace(" ", ".") + "@mail.com", (now - timedelta(days=200)).strftime(fmt)))
        cid = cur.lastrowid
        total = round(sum(PRODUCTS[i][2] * q for i, q in items), 2)
        cur.execute("INSERT INTO orders (id, customer_id, status, total, created_at) VALUES (?,?,?,?,?)",
                    (order_id, cid, status, total, (now - timedelta(minutes=minutes_ago)).strftime(fmt)))
        for i, q in items:
            cur.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (?,?,?,?)",
                        (order_id, i + 1, q, PRODUCTS[i][2]))

    # Renumber orders so the newest order is #10048 (two steps to avoid id collisions)
    shift = 10048 - order_id
    for delta in (1_000_000, shift - 1_000_000):
        cur.execute("UPDATE orders SET id = id + ?", (delta,))
        cur.execute("UPDATE order_items SET order_id = order_id + ?", (delta,))

    # Reviews
    for _ in range(300):
        cur.execute("INSERT INTO reviews (product_id, customer_id, rating, created_at) VALUES (?,?,?,?)",
                    (random.randint(1, len(PRODUCTS)), random.randint(1, customer_count),
                     random.choices([5, 4, 3, 2, 1], weights=[50, 30, 12, 5, 3])[0],
                     (now - timedelta(days=random.randint(0, 60))).strftime(fmt)))

    conn.commit()
    conn.close()
    print(f"Database created: {DB_PATH}")


if __name__ == "__main__":
    create_database(force=True)
