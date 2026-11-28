import json
import logging
import os
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from django.db import DatabaseError
from django.utils import timezone
from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem

from api.cache import invalidate_catalog_cache
from api.models import Product, ScrapeLog, SiteSetting, Store
from scrapers.normalization import (
    canonical_product_url,
    normalize_category,
    offer_is_valid,
    parse_clp,
)

logger = logging.getLogger(__name__)


class DjangoPersistencePipeline:
    def open_spider(self, spider):
        self.spider = spider
        self.started_at = timezone.now()
        self.started_clock = time.monotonic()
        self.items_found = 0
        self.items_saved = 0
        self.store = Store.objects.get(slug=spider.store_slug)
        self.minimum_discount = SiteSetting.get_solo().minimum_discount
        self.log = ScrapeLog.objects.create(
            store=self.store,
            execution_date=self.started_at,
            status=ScrapeLog.Status.RUNNING,
        )
        artifact = os.getenv("DEALI_SCRAPE_ARTIFACT_PATH", "")
        self.artifact_path = Path(artifact) if artifact else None
        if self.artifact_path:
            self.artifact_path.parent.mkdir(parents=True, exist_ok=True)

    def process_item(self, item, spider):
        self.items_found += 1
        data = ItemAdapter(item).asdict()
        normal_price = parse_clp(data.get("normal_price"))
        offer_price = parse_clp(data.get("offer_price"))
        product_url = canonical_product_url(
            data.get("product_url"), spider.store_slug
        )
        if (
            not str(data.get("name", "")).strip()
            or normal_price is None
            or offer_price is None
            or not product_url
            or not offer_is_valid(normal_price, offer_price, self.minimum_discount)
        ):
            raise DropItem("Oferta incompleta, URL no válida o descuento bajo el umbral.")

        image_url = str(data.get("image_url") or "").strip()[:500] or None
        category = normalize_category(data.get("category"), data.get("name"))
        try:
            product, _ = Product.objects.update_or_create(
                store=self.store,
                product_url=product_url,
                defaults={
                    "name": str(data["name"]).strip()[:255],
                    "normal_price": normal_price,
                    "offer_price": offer_price,
                    "image_url": image_url,
                    "category": category,
                    "last_updated": timezone.now(),
                    "is_active": True,
                },
            )
        except DatabaseError as exc:
            spider.errors.append("Error de persistencia en PostgreSQL.")
            logger.error(
                "Offer persistence failed; store=%s error=%s",
                spider.store_slug,
                type(exc).__name__,
            )
            raise

        self.items_saved += 1
        self._write_artifact(product)
        return item

    def close_spider(self, spider):
        errors = list(spider.errors)
        if self.items_found == 0 and not errors:
            errors.append("No se encontraron ofertas parseables.")
        if spider.blocked:
            status = (
                ScrapeLog.Status.PARTIAL
                if self.items_saved
                else ScrapeLog.Status.FAILED
            )
        elif errors:
            status = (
                ScrapeLog.Status.PARTIAL
                if self.items_saved
                else ScrapeLog.Status.FAILED
            )
        else:
            status = ScrapeLog.Status.SUCCESS

        self.log.duration_seconds = Decimal(
            str(round(time.monotonic() - self.started_clock, 2))
        )
        self.log.items_found = self.items_found
        self.log.items_saved = self.items_saved
        self.log.status = status
        self.log.blocked = bool(spider.blocked)
        self.log.error_trace = "\n".join(errors)[:3000]
        self.log.save(
            update_fields=[
                "duration_seconds",
                "items_found",
                "items_saved",
                "status",
                "blocked",
                "error_trace",
            ]
        )
        if self.items_saved:
            invalidate_catalog_cache()
        logger.info(
            "Scrape completed; store=%s status=%s found=%s saved=%s blocked=%s",
            spider.store_slug,
            status,
            self.items_found,
            self.items_saved,
            spider.blocked,
        )

    def _write_artifact(self, product):
        if not self.artifact_path:
            return
        record = {
            "store": product.store.slug,
            "name": product.name,
            "normal_price": product.normal_price,
            "offer_price": product.offer_price,
            "discount_percentage": str(product.discount_percentage),
            "product_url": product.product_url,
            "image_url": product.image_url,
            "category": product.category,
            "last_updated": product.last_updated.isoformat(),
        }
        try:
            with self.artifact_path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.spider.errors.append("No se pudo escribir el archivo consolidado.")
            logger.error(
                "Scrape artifact write failed; error=%s", type(exc).__name__
            )
