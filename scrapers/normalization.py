import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse, urlunparse

from api.catalog import allowed_hosts
from api.models import CATEGORY_CHOICES

PRICE_DIGITS = re.compile(r"[^\d]")
FOOD_CATEGORIES = {"Despensa", "Lácteos", "Carnes", "Bebidas", "Panadería"}
CATEGORY_KEYWORDS = {
    "Lácteos": ("leche", "yogur", "queso", "mantequilla", "crema"),
    "Carnes": ("carne", "pollo", "vacuno", "cerdo", "pescado", "atún"),
    "Limpieza": ("detergente", "limpieza", "lavaloza", "cloro", "papel higiénico"),
    "Bebidas": ("bebida", "jugo", "agua", "cerveza", "vino", "café"),
    "Panadería": ("pan ", "marraqueta", "hallulla", "pastel", "tortilla"),
}


def parse_clp(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return None
        if not amount.is_finite() or amount < 0:
            return None
        return int(amount)
    digits = PRICE_DIGITS.sub("", str(value))
    if not digits:
        return None
    return int(digits)


def normalize_category(value, product_name=""):
    candidate = str(value or "").strip().casefold()
    for label, _ in CATEGORY_CHOICES:
        if candidate == label.casefold():
            return label
    haystack = f"{candidate} {product_name}".casefold()
    for label, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            return label
    return "Despensa"


def canonical_product_url(value, store_slug):
    if not value:
        return None
    parsed = urlparse(str(value).strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not any(
        host == allowed or host.endswith(f".{allowed}")
        for allowed in allowed_hosts(store_slug)
    ):
        return None
    canonical = parsed._replace(
        scheme="https",
        netloc=f"www.{store_slug}.cl",
        query="",
        fragment="",
    )
    return urlunparse(canonical)[:500]


def is_food_category(category):
    return category in FOOD_CATEGORIES


def offer_is_valid(normal_price, offer_price, minimum_discount):
    normal = parse_clp(normal_price)
    offer = parse_clp(offer_price)
    if normal is None or offer is None or normal <= 0 or offer >= normal:
        return False
    return (normal - offer) * 100 / normal >= minimum_discount
