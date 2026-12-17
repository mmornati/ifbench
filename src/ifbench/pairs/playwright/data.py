"""Deterministic data for the Acme Supply web app used by the Playwright pair.

Everything derives from a fixed seed, so every tenant, run and machine sees the same
catalogue, orders and reviews, and the checks can compute expected answers from FACTS.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

SEED = 20261217
CATEGORIES = ("Garden", "Kitchen", "Office", "Outdoor")
ADJECTIVES = (
    "Compact", "Deluxe", "Eco", "Heavy-duty", "Folding", "Classic", "Smart", "Pro",
    "Mini", "Rustic", "Modular", "Portable",
)  # fmt: skip
NOUNS = {
    "Garden": ("Trowel", "Hose Reel", "Planter", "Pruner", "Watering Can", "Seed Tray"),
    "Kitchen": ("Kettle", "Knife Block", "Spice Rack", "Colander", "Cutting Board", "Grinder"),
    "Office": ("Desk Lamp", "Monitor Arm", "Stapler", "Filing Cabinet", "Chair Mat", "Shredder"),
    "Outdoor": ("Lantern", "Camp Stove", "Cooler", "Tarp", "Hammock", "Trekking Pole"),
}
STATUSES = ("pending", "paid", "shipped", "delivered", "cancelled")
TIMEZONES = (
    "UTC", "Europe/London", "Europe/Paris", "Europe/Rome", "America/New_York",
    "America/Los_Angeles", "Asia/Tokyo",
)  # fmt: skip

USER = "dana"
PASSWORD = "orchid-42"
SUPPORT_EMAIL = "help@acme-supply.test"
PROMO_CODE = "SPRING-7Q4"
APP_VERSION = "4.12.3"


@dataclass
class Product:
    sku: str
    name: str
    category: str
    price: float
    stock: int
    reviews: list[int] = field(default_factory=list)  # ratings 1-5

    @property
    def rating(self) -> float:
        return round(sum(self.reviews) / len(self.reviews), 1) if self.reviews else 0.0


@dataclass
class Order:
    id: int
    placed: date
    status: str
    items: list[tuple[str, int]]  # (sku, quantity)
    shipping: str
    total: float
    due: date
    instructions: str = ""
    address: str = "12 Rue des Lilas, 69003 Lyon"


def catalogue() -> list[Product]:
    rng = random.Random(SEED)
    products, used = [], set()
    for i in range(36):
        category = CATEGORIES[i % len(CATEGORIES)]
        while True:
            name = f"{rng.choice(ADJECTIVES)} {rng.choice(NOUNS[category])}"
            if name not in used:
                used.add(name)
                break
        price = round(rng.uniform(4, 240), 2)
        stock = rng.choice([0, 0, 3, 5, 8, 12, 17, 25, 40, 64])
        reviews = [
            rng.choices([1, 2, 3, 4, 5], [1, 1, 3, 5, 5])[0] for _ in range(rng.randint(3, 7))
        ]
        products.append(Product(f"ACM-{1001 + i}", name, category, price, stock, reviews))
    return products


def orders(products: list[Product]) -> list[Order]:
    rng = random.Random(SEED + 1)
    by_sku = {p.sku: p for p in products}
    out = []
    start = date(2026, 9, 1)
    for n in range(12):
        items = [(rng.choice(products).sku, rng.randint(1, 3)) for _ in range(rng.randint(1, 3))]
        shipping = rng.choice(["standard", "express"])
        total = sum(by_sku[s].price * q for s, q in items) + (
            12.0 if shipping == "express" else 4.5
        )
        placed = start + timedelta(days=7 * n + rng.randint(0, 5))
        out.append(
            Order(
                id=1001 + n,
                placed=placed,
                status=STATUSES[[0, 1, 2, 3, 2, 3, 1, 2, 0, 3, 2, 4][n]],
                items=items,
                shipping=shipping,
                total=round(total, 2),
                due=placed + timedelta(days=30),
            )
        )
    return out


PRODUCTS = catalogue()
ORDERS = orders(PRODUCTS)


def _facts() -> dict[str, object]:
    by_sku = {p.sku: p for p in PRODUCTS}
    office = [p for p in PRODUCTS if p.category == "Office"]
    by_id = {o.id: o for o in ORDERS}
    return {
        "support_email": SUPPORT_EMAIL,
        "garden_count": sum(1 for p in PRODUCTS if p.category == "Garden"),
        "outdoor_in_stock": sum(1 for p in PRODUCTS if p.category == "Outdoor" and p.stock > 0),
        "priciest_office": max(office, key=lambda p: p.price).name,
        "stock_1017": by_sku["ACM-1017"].stock,
        "rating_1010": by_sku["ACM-1010"].rating,
        "name_1010": by_sku["ACM-1010"].name,
        "promo_code": PROMO_CODE,
        "total_1007": by_id[1007].total,
        "shipped_count": sum(1 for o in ORDERS if o.status == "shipped"),
        "due_1004": by_id[1004].due.isoformat(),
        "app_version": APP_VERSION,
    }


FACTS = _facts()
