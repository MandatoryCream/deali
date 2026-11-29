from api.models import CATEGORY_CHOICES, STORE_CHOICES

STORE_URLS = {
    "jumbo": "https://www.jumbo.cl",
    "unimarc": "https://www.unimarc.cl",
}

def allowed_hosts(store_slug):
    return {
        "jumbo": ("jumbo.cl",),
        "unimarc": ("unimarc.cl",),
    }.get(store_slug, ())

def normalize_store_slug(value):
    normalized = (value or "").strip().lower()
    valid = {slug for slug, _ in STORE_CHOICES}
    return normalized if normalized in valid else ""

def normalize_category(value):
    normalized = (value or "").strip().casefold()
    for label, _ in CATEGORY_CHOICES:
        if label.casefold() == normalized:
            return label
    return ""
