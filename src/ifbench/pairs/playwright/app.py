"""Acme Supply: a small web shop the Playwright pair drives through a real browser.

One threaded HTTP server per evaluation. Every task gets its own tenant under
`/t/<tenant>/`, with its own copy of the mutable state and cookies scoped to that
path, so tasks never see each other's logins, carts or edits. Pages are rendered on
the server with a little JavaScript where a real site would need it (lazy-loaded
reviews, a hover tooltip, a confirm dialog, a modal, a new tab).
"""

from __future__ import annotations

import copy
import html
import json
import secrets
import threading
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .data import (
    APP_VERSION,
    CATEGORIES,
    ORDERS,
    PASSWORD,
    PRODUCTS,
    PROMO_CODE,
    SUPPORT_EMAIL,
    TIMEZONES,
    USER,
    Order,
)

PAGE_SIZE = 10
SHIPPING_FEES = {"standard": 4.5, "express": 12.0}


@dataclass
class Tenant:
    orders: list[Order] = field(default_factory=lambda: copy.deepcopy(ORDERS))
    settings: dict[str, Any] = field(
        default_factory=lambda: {"display_name": "Dana", "timezone": "UTC", "newsletter": False}
    )
    tickets: list[dict[str, Any]] = field(default_factory=list)
    sessions: set[str] = field(default_factory=set)
    carts: dict[str, dict[str, int]] = field(default_factory=dict)

    def state(self) -> dict[str, Any]:
        """What the checks read back: plain JSON."""
        return {
            "settings": dict(self.settings),
            "tickets": [dict(t) for t in self.tickets],
            "orders": {
                str(o.id): {
                    "status": o.status,
                    "items": [list(i) for i in o.items],
                    "shipping": o.shipping,
                    "instructions": o.instructions,
                    "address": o.address,
                    "total": o.total,
                }
                for o in self.orders
            },
        }


class App:
    def __init__(self) -> None:
        self.tenants: dict[str, Tenant] = {}
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None

    # lifecycle -------------------------------------------------------------------------
    def start(self, host: str = "127.0.0.1", port: int = 0) -> str:
        app = self

        class Handler(_Handler):
            pass

        Handler.app = app
        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://{host}:{self.server.server_address[1]}"

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def new_tenant(self) -> str:
        tid = secrets.token_hex(4)
        with self.lock:
            self.tenants[tid] = Tenant()
        return tid

    def drop_tenant(self, tid: str) -> None:
        with self.lock:
            self.tenants.pop(tid, None)

    def state(self, tid: str) -> dict[str, Any]:
        with self.lock:
            return self.tenants[tid].state()


# Rendering -------------------------------------------------------------------------------

CSS = """body{font-family:system-ui,sans-serif;margin:0;color:#222}
header{background:#24324a;color:#fff;padding:10px 20px;display:flex;gap:18px;align-items:center}
header a{color:#fff}main{padding:20px}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}footer{padding:20px;
color:#666;border-top:1px solid #ddd}.promo{background:#fde7b0;padding:8px 20px;cursor:help}
#tip{display:none;background:#333;color:#fff;padding:6px;position:absolute}
.modal{position:fixed;inset:30% 30%;background:#fff;border:2px solid #333;padding:20px}"""


def e(value: Any) -> str:
    return html.escape(str(value))


def money(value: float) -> str:
    return f"€{value:,.2f}"


def human_date(d) -> str:
    return d.strftime("%-d %B %Y")


def page(base: str, title: str, body: str, logged_in: bool) -> str:
    account = (
        f'<a href="{base}/account/orders">My orders</a> <a href="{base}/account/settings">'
        f'Settings</a> <form method="post" action="{base}/logout" style="display:inline">'
        "<button>Log out</button></form>"
        if logged_in
        else f'<a href="{base}/login">Log in</a>'
    )
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{e(title)} · Acme
Supply</title><style>{CSS}</style></head><body><header><strong>Acme Supply</strong>
<a href="{base}/">Home</a><a href="{base}/products">Products</a><a href="{base}/cart">Cart</a>
<a href="{base}/support/new">Support</a>{account}</header><main><h1>{e(title)}</h1>{body}</main>
<footer>Questions? Write to <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a> ·
<button id="about">About</button></footer>
<div id="about-modal" class="modal" role="dialog" aria-label="About" hidden>
<p>Acme Supply storefront</p><p id="version"></p><button id="about-close">Close</button></div>
<script>
document.getElementById('about').onclick=()=>{{document.getElementById('version').textContent=
'Version {APP_VERSION}';document.getElementById('about-modal').hidden=false}};
document.getElementById('about-close').onclick=()=>{{document.getElementById('about-modal').hidden=true}};
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    app: App
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:  # quiet
        pass

    # plumbing --------------------------------------------------------------------------
    def _route(self) -> tuple[str, str, Tenant] | None:
        parts = urlsplit(self.path).path.split("/")
        if len(parts) < 3 or parts[1] != "t" or parts[2] not in self.app.tenants:
            self._send(404, "<h1>Not found</h1>")
            return None
        tid = parts[2]
        rest = "/" + "/".join(parts[3:])
        return tid, rest.rstrip("/") or "/", self.app.tenants[tid]

    def _query(self) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}

    def _form(self) -> dict[str, list[str]]:
        length = int(self.headers.get("Content-Length") or 0)
        return parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)

    def _session(self, tenant: Tenant) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie") or "")
        sid = cookie.get("sid")
        return sid.value if sid and sid.value in tenant.sessions else None

    def _cart_id(self) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie") or "")
        cid = cookie.get("cart")
        return cid.value if cid else None

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8",
              headers: dict[str, str] | None = None) -> None:  # fmt: skip
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, to: str, cookies: list[str] | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", to)
        for c in cookies or []:
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # GET -------------------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        routed = self._route()
        if not routed:
            return
        tid, path, tenant = routed
        base = f"/t/{tid}"
        user = self._session(tenant)
        with self.app.lock:
            out = self._get(base, path, tenant, user)
        if out is None:
            self._send(404, page(base, "Not found", "<p>No such page.</p>", bool(user)))
        elif isinstance(out, tuple):
            self._redirect(*out)
        elif out.startswith("{") or out.startswith("["):
            self._send(200, out, "application/json")
        else:
            self._send(200, out)

    def _get(self, base: str, path: str, tenant: Tenant, user: str | None):
        logged = bool(user)
        if path == "/":
            body = (
                f'<div class="promo" id="promo">Spring sale: hover here to reveal your discount'
                f' code.</div><div id="tip" role="tooltip"></div>'
                f'<p>Welcome to Acme Supply. Browse <a href="{base}/products">all products</a>.</p>'
                "<script>const p=document.getElementById('promo'),t=document.getElementById('tip');"
                f"p.onmouseenter=()=>{{t.textContent='Use code {PROMO_CODE} at checkout';"
                "t.style.display='block'}};p.onmouseleave=()=>{t.style.display='none'};</script>"
            )
            return page(base, "Home", body, logged)
        if path == "/products":
            return page(base, "Products", self._products(base), logged)
        if path.startswith("/products/"):
            return self._product(base, path.split("/")[2], logged)
        if path.startswith("/api/reviews/"):
            sku = path.split("/")[3]
            product = next((p for p in PRODUCTS if p.sku == sku), None)
            if not product:
                return None
            names = ["Alex", "Sam", "Jo", "Kim", "Lou", "Max", "Noa"]
            return json.dumps(
                [{"author": names[i], "rating": r} for i, r in enumerate(product.reviews)]
            )
        if path == "/login":
            return page(base, "Log in", _login_form(base, self._query().get("error")), logged)
        if path == "/cart":
            return page(base, "Cart", self._cart(base, tenant), logged)
        if path == "/checkout":
            return page(base, "Checkout", self._checkout(base, tenant), logged)
        if path == "/support/new":
            return page(base, "Contact support", _support_form(base), logged)
        if path.startswith("/support/tickets/"):
            n = path.split("/")[3]
            t = next((t for t in tenant.tickets if t["id"] == n), None)
            if not t:
                return None
            return page(base, f"Ticket {n}", f"<p>Thanks, we received ticket {e(n)}: "
                        f"{e(t['subject'])}.</p>", logged)  # fmt: skip
        if path.startswith("/account"):
            if not logged:
                return (f"{base}/login?next={path}",)
            return self._account(base, path, tenant)
        return None

    def _products(self, base: str) -> str:
        q = self._query()
        cat = q.get("category", "")
        items = [p for p in PRODUCTS if not cat or p.category == cat]
        if q.get("sort") == "price":
            items = sorted(items, key=lambda p: p.price)
        pages = max(1, -(-len(items) // PAGE_SIZE))
        n = min(max(int(q.get("page", "1") or 1), 1), pages)
        rows = "".join(
            f'<tr><td><a href="{base}/products/{p.sku}">{e(p.name)}</a></td><td>{p.sku}</td>'
            f"<td>{e(p.category)}</td><td>{money(p.price)}</td></tr>"
            for p in items[(n - 1) * PAGE_SIZE : n * PAGE_SIZE]
        )
        options = "".join(
            f'<option value="{c}"{" selected" if c == cat else ""}>{c}</option>' for c in CATEGORIES
        )
        extra = f"&category={cat}" if cat else ""
        links = []
        if n > 1:
            links.append(f'<a href="{base}/products?page={n - 1}{extra}">Previous</a>')
        if n < pages:
            links.append(f'<a href="{base}/products?page={n + 1}{extra}">Next</a>')
        return (
            f'<form method="get" action="{base}/products"><label>Category <select name="category">'
            f'<option value="">All</option>{options}</select></label> '
            "<button>Filter</button></form>"
            f"<p>Page {n} of {pages}</p><table><thead><tr><th>Product</th><th>SKU</th>"
            f"<th>Category</th><th>Price</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<p>{' '.join(links)}</p>"
        )

    def _product(self, base: str, sku: str, logged: bool) -> str | None:
        p = next((p for p in PRODUCTS if p.sku == sku), None)
        if not p:
            return None
        stock = f"{p.stock} in stock" if p.stock else "Out of stock"
        body = (
            f"<p>SKU {p.sku} · {e(p.category)}</p><p>Price: {money(p.price)}</p><p>{stock}</p>"
            f'<form method="post" action="{base}/cart/add"><input type="hidden" name="sku" '
            f'value="{p.sku}"><label>Quantity <input name="qty" type="number" value="1" min="1">'
            "</label> <button>Add to cart</button></form>"
            '<h2>Reviews</h2><button id="load">Load reviews</button><ul id="reviews"></ul>'
            f"<script>document.getElementById('load').onclick=async()=>{{const r=await fetch("
            f"'{base}/api/reviews/{p.sku}');const l=await r.json();document.getElementById("
            "'reviews').innerHTML=l.map(x=>`<li>${x.author}: ${x.rating} / 5</li>`).join('');}};"
            "</script>"
        )
        return page(base, p.name, body, logged)

    def _cart(self, base: str, tenant: Tenant) -> str:
        cart = tenant.carts.get(self._cart_id() or "", {})
        if not cart:
            return "<p>Your cart is empty.</p>"
        by_sku = {p.sku: p for p in PRODUCTS}
        rows = "".join(
            f"<tr><td>{e(by_sku[s].name)}</td><td>{s}</td><td>{q}</td>"
            f'<td><form method="post" action="{base}/cart/remove"><input type="hidden" '
            f'name="sku" value="{s}"><button>Remove</button></form></td></tr>'
            for s, q in cart.items()
        )
        return (
            f"<table><thead><tr><th>Product</th><th>SKU</th><th>Qty</th><th></th></tr></thead>"
            f'<tbody>{rows}</tbody></table><p><a href="{base}/checkout">Proceed to checkout</a></p>'
        )

    def _checkout(self, base: str, tenant: Tenant) -> str:
        if not tenant.carts.get(self._cart_id() or ""):
            return "<p>Your cart is empty.</p>"
        if not self._session(tenant):
            return f'<p>Please <a href="{base}/login?next=/checkout">log in</a> to check out.</p>'
        return (
            f'<form method="post" action="{base}/checkout"><fieldset><legend>Shipping</legend>'
            '<label><input type="radio" name="shipping" value="standard" checked> Standard (€4.50)'
            '</label><label><input type="radio" name="shipping" value="express"> Express (€12.00)'
            '</label></fieldset><label>Delivery address <input name="address" size="50"></label>'
            "<p><button>Place order</button></p></form>"
        )

    def _account(self, base: str, path: str, tenant: Tenant) -> str | None:
        if path == "/account/orders":
            rows = "".join(
                f'<tr><td><a href="{base}/account/orders/{o.id}">#{o.id}</a></td>'
                f"<td>{o.placed.isoformat()}</td><td>{o.status}</td><td>{money(o.total)}</td>"
                f'<td><a href="{base}/account/orders/{o.id}/invoice" target="_blank">Invoice</a>'
                "</td></tr>"
                for o in tenant.orders
            )
            return page(
                base,
                "My orders",
                "<table><thead><tr><th>Order</th><th>Placed</th><th>Status</th><th>Total</th>"
                f"<th></th></tr></thead><tbody>{rows}</tbody></table>",
                True,
            )
        if path == "/account/settings":
            return page(base, "Settings", _settings_form(base, tenant.settings), True)
        parts = path.split("/")
        if len(parts) >= 4 and parts[3].isdigit():
            order = next((o for o in tenant.orders if o.id == int(parts[3])), None)
            if not order:
                return None
            if len(parts) == 5 and parts[4] == "invoice":
                return page(
                    base,
                    f"Invoice for order #{order.id}",
                    f"<p>Amount: {money(order.total)}</p><p>Payment due: "
                    f"{human_date(order.due)}</p>",
                    True,
                )
            return page(base, f"Order #{order.id}", _order_detail(base, order), True)
        return None

    # POST ------------------------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        routed = self._route()
        if not routed:
            return
        tid, path, tenant = routed
        base = f"/t/{tid}"
        form = {k: v[-1] for k, v in self._form().items()}
        with self.app.lock:
            out = self._post(base, path, tenant, form)
        if out is None:
            self._send(404, "<h1>Not found</h1>")
        else:
            self._redirect(*out)

    def _post(self, base: str, path: str, tenant: Tenant, form: dict[str, str]):
        cookie_path = f"Path={base}/; HttpOnly; SameSite=Lax"
        if path == "/login":
            nxt = form.get("next") or "/account/orders"
            if form.get("username") == USER and form.get("password") == PASSWORD:
                sid = secrets.token_hex(8)
                tenant.sessions.add(sid)
                return (f"{base}{nxt}", [f"sid={sid}; {cookie_path}"])
            return (f"{base}/login?error=1",)
        if path == "/logout":
            return (f"{base}/", [f"sid=; Max-Age=0; {cookie_path}"])
        if path == "/cart/add":
            cid = self._cart_id() or secrets.token_hex(8)
            cart = tenant.carts.setdefault(cid, {})
            sku = form.get("sku", "")
            if any(p.sku == sku for p in PRODUCTS):
                qty = max(1, int(form.get("qty") or 1))
                cart[sku] = cart.get(sku, 0) + qty
            return (f"{base}/cart", [f"cart={cid}; {cookie_path}"])
        if path == "/cart/remove":
            tenant.carts.get(self._cart_id() or "", {}).pop(form.get("sku", ""), None)
            return (f"{base}/cart",)
        if path == "/checkout":
            cart = tenant.carts.get(self._cart_id() or "")
            if not cart or not self._session(tenant):
                return (f"{base}/cart",)
            shipping = form.get("shipping", "standard")
            by_sku = {p.sku: p for p in PRODUCTS}
            total = sum(by_sku[s].price * q for s, q in cart.items()) + SHIPPING_FEES.get(
                shipping, 4.5
            )
            last = tenant.orders[-1]
            order = Order(
                id=max(o.id for o in tenant.orders) + 1,
                placed=last.placed,
                status="paid",
                items=list(cart.items()),
                shipping=shipping,
                total=round(total, 2),
                due=last.due,
                address=form.get("address", ""),
            )
            tenant.orders.append(order)
            cart.clear()
            return (f"{base}/account/orders/{order.id}",)
        if path == "/support/new":
            n = f"T-{len(tenant.tickets) + 1:03d}"
            tenant.tickets.append(
                {
                    "id": n,
                    "category": form.get("category", ""),
                    "priority": form.get("priority", ""),
                    "subject": form.get("subject", ""),
                    "message": form.get("message", ""),
                }
            )
            return (f"{base}/support/tickets/{n}",)
        if not self._session(tenant):
            return (f"{base}/login",)
        if path == "/account/settings":
            tz = form.get("timezone", "UTC")
            tenant.settings = {
                "display_name": form.get("display_name", "").strip(),
                "timezone": tz if tz in TIMEZONES else "UTC",
                "newsletter": form.get("newsletter") == "on",
            }
            return (f"{base}/account/settings?saved=1",)
        parts = path.split("/")
        if len(parts) == 5 and parts[3].isdigit():
            order = next((o for o in tenant.orders if o.id == int(parts[3])), None)
            if not order:
                return None
            if parts[4] == "cancel" and order.status in ("pending", "paid"):
                order.status = "cancelled"
            elif parts[4] == "instructions":
                order.instructions = form.get("instructions", "").strip()
            return (f"{base}/account/orders/{order.id}",)
        return None


def _login_form(base: str, error: str | None) -> str:
    msg = '<p role="alert">Wrong username or password.</p>' if error else ""
    return (
        f'{msg}<form method="post" action="{base}/login"><label>Username <input name="username">'
        '</label> <label>Password <input name="password" type="password"></label> '
        "<button>Log in</button></form>"
    )


def _support_form(base: str) -> str:
    radios = "".join(
        f'<label><input type="radio" name="category" value="{c}"> {c}</label>'
        for c in ("Billing", "Technical", "Shipping")
    )
    return (
        f'<form method="post" action="{base}/support/new"><fieldset><legend>Category</legend>'
        f'{radios}</fieldset><label>Priority <select name="priority"><option>Low</option>'
        "<option selected>Normal</option><option>Urgent</option></select></label><br>"
        '<label>Subject <input name="subject" size="40"></label><br><label>Message <textarea '
        'name="message" rows="4" cols="50"></textarea></label><br><button>Send</button></form>'
    )


def _settings_form(base: str, s: dict[str, Any]) -> str:
    options = "".join(
        f"<option{' selected' if tz == s['timezone'] else ''}>{tz}</option>" for tz in TIMEZONES
    )
    checked = " checked" if s["newsletter"] else ""
    return (
        f'<form method="post" action="{base}/account/settings"><label>Display name <input '
        f'name="display_name" value="{e(s["display_name"])}"></label><br><label>Time zone '
        f'<select name="timezone">{options}</select></label><br><label><input type="checkbox" '
        f'name="newsletter"{checked}> Send me the newsletter</label><br>'
        "<button>Save</button></form>"
    )


def _order_detail(base: str, o: Order) -> str:
    by_sku = {p.sku: p for p in PRODUCTS}
    items = "".join(f"<li>{q} × {e(by_sku[s].name)} ({s})</li>" for s, q in o.items)
    cancel = (
        f'<form method="post" action="{base}/account/orders/{o.id}/cancel" '
        "onsubmit=\"return confirm('Cancel this order? This cannot be undone.')\">"
        "<button>Cancel order</button></form>"
        if o.status in ("pending", "paid")
        else ""
    )
    return (
        f"<p>Status: {o.status}</p><p>Placed: {o.placed.isoformat()}</p><p>Shipping: "
        f"{o.shipping}</p><p>Total: {money(o.total)}</p><ul>{items}</ul>{cancel}"
        f'<form method="post" action="{base}/account/orders/{o.id}/instructions"><label>Delivery '
        f'instructions <textarea name="instructions">{e(o.instructions)}</textarea></label> '
        "<button>Save instructions</button></form>"
    )
