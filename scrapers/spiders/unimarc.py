import json

from scrapers.spiders.base import BaseStoreSpider, extract_jsonld_products
from scrapers.normalization import canonical_product_url, parse_clp


def _product_nodes(value):
    if isinstance(value, list):
        for entry in value:
            yield from _product_nodes(entry)
    elif isinstance(value, dict):
        price_detail = value.get("priceDetail")
        if (
            isinstance(price_detail, dict)
            and value.get("name")
            and value.get("slug")
            and isinstance(value.get("images"), list)
        ):
            yield value
        for nested_value in value.values():
            yield from _product_nodes(nested_value)


def extract_vtex_products(response):
    script = response.css("script#__NEXT_DATA__::text").get()
    if not script:
        return
    try:
        payload = json.loads(script)
    except (json.JSONDecodeError, TypeError):
        return

    for product in _product_nodes(payload):
        price_detail = product["priceDetail"]
        normal_price = parse_clp(price_detail.get("listPrice"))
        offer_price = parse_clp(price_detail.get("discountPrice"))
        if (
            normal_price is None
            or offer_price is None
            or normal_price <= offer_price
        ):
            continue

        slug = str(product.get("slug") or "").strip()
        if slug and not slug.startswith("/"):
            slug = f"/{slug}"
        if slug.endswith("/p"):
            slug = slug[:-2]
        product_url = canonical_product_url(
            response.urljoin(f"/product{slug}"),
            "unimarc",
        )
        if not product_url:
            continue

        images = product.get("images") or []
        image = images[0] if images else None
        image_url = (
            response.urljoin(image)
            if isinstance(image, str) and image
            else None
        )
        categories = product.get("categories") or []
        category = product.get("categorySlug") or (
            categories[0] if categories else ""
        )
        yield {
            "name": str(
                product.get("name") or product.get("nameComplete") or ""
            ).strip(),
            "normal_price": normal_price,
            "offer_price": offer_price,
            "product_url": product_url,
            "image_url": image_url,
            "category": str(category),
        }


class UnimarcSpider(BaseStoreSpider):
    name = "unimarc"
    store_slug = "unimarc"
    allowed_domains = ["unimarc.cl"]
    listing_url = (
        "https://www.unimarc.cl/category/despensa"
        "?categories=despensa&orderBy=OrderByBestDiscountDESC"
    )
    custom_settings = {
        "PLAYWRIGHT_PROCESS_REQUEST_HEADERS": None,
    }

    def extract_products(self, response):
        seen_urls = set()
        for extractor in (
            extract_jsonld_products(response, self.store_slug),
            extract_vtex_products(response),
        ):
            for data in extractor:
                if data["product_url"] in seen_urls:
                    continue
                seen_urls.add(data["product_url"])
                yield data
