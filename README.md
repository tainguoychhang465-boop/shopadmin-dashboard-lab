# ShopAdmin Dashboard (Python Flask API)

All dashboard data is loaded by JavaScript (`fetch`) from the Python server's JSON API.
The server reads it from a SQLite database (`shop.db`).

## Screenshots
### Dashboard
![Dashboard](screenshots/dashboard.png)

### Product Management
![Products page](screenshots/products.png)

### Add product (with image upload)
![Add product form](screenshots/add-product.png)

## Run
```
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:8000. `shop.db` is created automatically on first run
(rebuild it with `python database.py`).

## Files
| File | Purpose |
|---|---|
| `app.py` | Flask server + dashboard API endpoints |
| `products_api.py` | Product Management API (products, images, categories, stock) |
| `database.py` | SQLite schema + sample data |
| `static/index.html` | Dashboard page (`/`) |
| `static/products.html` | Products page (`/products`) |
| `static/style.css` | Styling |
| `static/common.js` | Shared: API helper, sidebar menu, top bar |
| `static/app.js` | Dashboard: cards, charts, tables |
| `static/products.js` | Products page: table, forms, upload, stock, categories |
| `static/uploads/` | Uploaded product images |

## API endpoints
| Endpoint | Used for |
|---|---|
| `GET /api/admin` | Admin name/role/email, notification bell |
| `GET /api/menu` | Sidebar menu, Orders badge (pending orders, last 24h) |
| `GET /api/stats?days=30` | 4 KPI cards + % change vs previous period |
| `GET /api/sales-overview?days=30` | Sales line chart (this vs last period) |
| `GET /api/order-status?days=30` | Order status donut chart |
| `GET /api/recent-orders?limit=5` | Recent orders table |
| `GET /api/orders/<id>` | Order detail popup (View button) |
| `GET /api/top-products?days=30&limit=4` | Top selling products |
| `GET /api/search?q=text` | Search box (products + orders) |

`days` can be 7, 14 or 30 (the date-range dropdown).

## Product images
Products are computer accessories. Each product's photo URL is stored in the `products.image`
column and returned by the API. The photos are real, freely licensed pictures from
[Wikimedia Commons](https://commons.wikimedia.org), loaded as 200px thumbnails
(internet connection required).

## Product Management (`/products`)
| Feature | How | API |
|---|---|---|
| Add product | **Add product** button | `POST /api/products` (form data) |
| Edit product | pencil icon | `PUT /api/products/<id>` |
| Delete product | trash icon, or select rows → **Delete** | `DELETE /api/products/<id>`, `POST /api/products/bulk` |
| Upload image | click/drag into the image box (PNG/JPG/GIF/WEBP, max 5 MB) | sent with add/edit; saved in `static/uploads/` |
| Manage categories | **Categories** button: add, rename, delete | `GET/POST /api/categories`, `PUT/DELETE /api/categories/<id>` |
| Manage stock | boxes icon: add / remove / set, with reason + history | `PATCH /api/products/<id>/stock`, `GET /api/products/<id>/stock` |
| Search / filter / sort / pages | toolbar, status tabs, pager | `GET /api/products?q=&status=&category_id=&sort=&page=` |
| Export | **Export** button or bulk bar | `GET /api/products/export.csv` |

Notes: deleting a category does not delete its products (they become "Uncategorized").
Deleting a product keeps past orders (they show "Deleted product").
