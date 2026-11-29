import json
import logging
import os
import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import scrapy
from scrapy.exceptions import CloseSpider

from api.catalog import allowed_hosts
from scrapers.items import RawOffer
from scrapers.normalization import canonical_product_url, parse_clp

logger = logging.getLogger(__name__)
BLOCKED_STATUS_CODES = {429}
BLOCKED_MARKERS = (
    "verify you are human",
    "captcha",
    "unusual traffic",
    "robot check",
    "robot or human",
)
URL_WITH_QUERY = re.compile(r"(https?://[^\s?#]+)\?[^\s#]*")


def _as_list(value):
    return value if isinstance(value, list) else [value]


def _product_nodes(value):
    if isinstance(value, list):
        for entry in value:
            yield from _product_nodes(entry)
    elif isinstance(value, dict):
        types = _as_list(value.get("@type", []))
        if any(str(item).casefold() == "product" for item in types):
            yield value
        for key in ("@graph", "itemListElement", "item"):
            if key in value:
                yield from _product_nodes(value[key])


def _price_candidates(product, offers):
    normal_values = []
    for spec in _as_list(product.get("priceSpecification", [])):
        if isinstance(spec, dict):
            price_type = str(spec.get("priceType", "")).casefold()
            if (
                "list" in price_type
                or "regular" in price_type
                or "strikethrough" in price_type
            ):
                normal_values.append(spec.get("price"))
    for spec in _as_list(offers.get("priceSpecification", [])):
        if isinstance(spec, dict):
            price_type = str(spec.get("priceType", "")).casefold()
            if (
                "list" in price_type
                or "regular" in price_type
                or "strikethrough" in price_type
            ):
                normal_values.append(spec.get("price"))
    normal_values.extend(
        [product.get("listPrice"), product.get("regularPrice"), offers.get("highPrice")]
    )
    normal = next((parse_clp(value) for value in normal_values if parse_clp(value)), None)
    offer = parse_clp(offers.get("lowPrice") or offers.get("price"))
    return normal, offer


def extract_jsonld_products(response, store_slug):
    for script in response.css('script[type="application/ld+json"]::text').getall():
        try:
            payload = json.loads(script)
        except (json.JSONDecodeError, TypeError):
            continue
        for product in _product_nodes(payload):
            offers = product.get("offers", {})
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            if not isinstance(offers, dict):
                continue
            name = str(product.get("name") or "").strip()
            normal, offer = _price_candidates(product, offers)
            raw_url = product.get("url") or offers.get("url") or response.url
            product_url = canonical_product_url(response.urljoin(str(raw_url)), store_slug)
            image = product.get("image")
            if isinstance(image, list):
                image = image[0] if image else None
            if isinstance(image, dict):
                image = image.get("url")
            image_url = response.urljoin(str(image)) if image else None
            category = product.get("category") or ""
            if name and product_url and normal and offer is not None:
                yield {
                    "name": name,
                    "normal_price": normal,
                    "offer_price": offer,
                    "product_url": product_url,
                    "image_url": image_url,
                    "category": str(category),
                }


class BaseStoreSpider(scrapy.Spider):
    store_slug = ""
    listing_url = ""
    allowed_domains = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen_urls = set()
        self.scheduled_urls = set()
        self.visited_pages = set()
        self.errors = []
        self.blocked = False
        self.max_products = int(os.getenv("DEALI_SCRAPE_MAX_PRODUCTS", "400"))
        self.max_pages = max(1, int(os.getenv("DEALI_SCRAPE_MAX_PAGES", "3")))

    async def start(self):
        self.visited_pages.add(self.listing_url)
        yield scrapy.Request(
            self.listing_url,
            callback=self.parse,
            errback=self.request_failed,
            meta={"playwright": True, "page_num": 1},
            dont_filter=True,
        )

    def parse(self, response):
        self._check_response(response)

        emitted = 0
        for data in self.extract_products(response):
            if data["product_url"] in self.seen_urls:
                continue
            if len(self.seen_urls) >= self.max_products:
                break
            self.seen_urls.add(data["product_url"])
            yield self._item(data)
            emitted += 1
        if len(self.seen_urls) >= self.max_products:
            return

        page_num = response.request.meta.get("page_num", 1) if response.request else 1
        if page_num < self.max_pages:
            next_url = self._next_page_url(response, page_num, emitted)
            if next_url and next_url not in self.visited_pages:
                self.visited_pages.add(next_url)
                yield scrapy.Request(
                    next_url,
                    callback=self.parse,
                    errback=self.request_failed,
                    meta={"playwright": True, "page_num": page_num + 1},
                    dont_filter=True,
                )

        for href in response.css("a::attr(href)").getall():
            product_url = canonical_product_url(response.urljoin(href), self.store_slug)
            if (
                not product_url
                or product_url in self.seen_urls
                or product_url in self.scheduled_urls
                or len(self.scheduled_urls) >= self.max_products
                or not self._looks_like_product(product_url)
            ):
                continue
            self.scheduled_urls.add(product_url)
            yield scrapy.Request(
                product_url,
                callback=self.parse_product,
                errback=self.request_failed,
                meta={"playwright": True},
            )

    def parse_product(self, response):
        self._check_response(response)
        for data in self.extract_products(response):
            if (
                data["product_url"] in self.seen_urls
                or len(self.seen_urls) >= self.max_products
            ):
                continue
            self.seen_urls.add(data["product_url"])
            yield self._item(data)

    def request_failed(self, failure):
        response = getattr(failure.value, "response", None)
        status_code = getattr(response, "status", None)
        if response is not None:
            block_reason = self._blocking_reason(response)
            if block_reason:
                self._mark_blocked(block_reason)
                return
        if status_code == 403:
            self._record_access_denied()
            return
        error_type = type(failure.value).__name__
        error_message = " ".join(failure.getErrorMessage().split())
        error_message = URL_WITH_QUERY.sub(r"\1?<redacted>", error_message)[:240]
        diagnostic = f"{error_type}: {error_message}" if error_message else error_type
        self.errors.append(f"Solicitud fallida ({diagnostic}).")
        logger.warning(
            "Spider request failed; store=%s error=%s",
            self.store_slug,
            diagnostic,
        )

    def _blocking_reason(self, response):
        if response.status in BLOCKED_STATUS_CODES:
            return f"HTTP {response.status}"
        challenge_text = " ".join(
            response.xpath(
                "//title//text() | "
                "//body//text()[not(ancestor::script or ancestor::style)]"
            ).getall()
        )[:20000].casefold()
        if any(marker in challenge_text for marker in BLOCKED_MARKERS):
            return "desafío o página de bloqueo detectada"
        return ""

    def _check_response(self, response):
        block_reason = self._blocking_reason(response)
        if block_reason:
            self._mark_blocked(block_reason)
            raise CloseSpider("store blocked the crawler")
        if response.status == 403:
            self._record_access_denied()
            raise CloseSpider("store denied the request")

    def _record_access_denied(self):
        message = "Solicitud denegada por el servidor (HTTP 403)."
        self.errors.append(message)
        logger.warning("Spider request denied; store=%s status=403", self.store_slug)

    def extract_products(self, response):
        return extract_jsonld_products(response, self.store_slug)

    def _mark_blocked(self, reason):
        self.blocked = True
        self.errors.append(f"Bloqueo detectado: {reason}.")
        logger.warning("Spider blocked; store=%s reason=%s", self.store_slug, reason)

    def _looks_like_product(self, url):
        path = urlparse(url).path.casefold()
        return any(
            marker in path
            for marker in ("/p/", "/ip/", "/product/", "/producto/")
        )

    def _next_page_url(self, response, page_num, emitted):
        next_href = response.css('link[rel="next"]::attr(href), a[rel="next"]::attr(href)').get()
        if next_href:
            return response.urljoin(next_href)
        if emitted <= 0:
            return None
        parsed = urlparse(response.url)
        query = parse_qs(parsed.query)
        query["page"] = [str(page_num + 1)]
        return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))

    def _item(self, data):
        return RawOffer(
            store=self.store_slug,
            name=data["name"],
            normal_price=data["normal_price"],
            offer_price=data["offer_price"],
            product_url=data["product_url"],
            image_url=data["image_url"],
            category=data["category"],
        )
