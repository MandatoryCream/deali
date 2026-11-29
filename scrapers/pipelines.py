import json
import logging
import os
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from asgiref.sync import sync_to_async
from django.db import DatabaseError
from django.utils import timezone
from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem
from scrapy.pipelines import ItemPipelineManager
from scrapy.utils.defer import deferred_from_coro

from api.cache import invalidate_catalog_cache
from api.models import Product, ScrapeLog, SiteSetting, Store
from scrapers.normalization import (
    canonical_product_url,
    is_food_category,
    normalize_category,
    offer_is_valid,
    parse_clp,
)

logger = logging.getLogger(__name__)


class DjangoPersistencePipeline:
    @classmethod
    def from_crawler(cls, crawler):
        pipeline = cls()
        pipeline.crawler = crawler
        pipeline._uses_async_lifecycle = hasattr(
            ItemPipelineManager, "open_spider_async"
        )
        return pipeline

    def open_spider(self, spider=None):
        spider = spider or self.crawler.spider
        self.spider = spider
        self.store = None
        self.log = None
        self.minimum_discount = None
        self.artifact_path = None
        self.started_at = timezone.now()
        self.started_clock = time.monotonic()
        self.items_found = 0
        self.items_saved = 0
        return self._lifecycle_result(self._open_spider_async(spider))

    def _lifecycle_result(self, coroutine):
        if self._uses_async_lifecycle:
            return coroutine
        return deferred_from_coro(coroutine)

    async def _open_spider_async(self, spider):
        await sync_to_async(self._open_spider, thread_sensitive=True)(spider)

    def _open_spider(self, spider):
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

    async def process_item(self, item, spider=None):
        spider = spider or self.spider
        self.items_found += 1
        data = ItemAdapter(item).asdict()
        normal_price = parse_clp(data.get("normal_price"))
        offer_price = parse_clp(data.get("offer_price"))
        product_url = canonical_product_url(
            data.get("product_url"), spider.store_slug
        )
        name = str(data.get("name", "")).strip()
        if not name or not product_url or not offer_is_valid(
            normal_price, offer_price, self.minimum_discount
        ):
            raise DropItem("Oferta incompleta, URL no válida o descuento bajo el umbral.")

        image_url = str(data.get("image_url") or "").strip()[:500] or None
        category = normalize_category(data.get("category"), data.get("name"))
        if not is_food_category(category):
            raise DropItem("Producto fuera de categorías alimenticias.")
        try:
            await sync_to_async(self._persist_offer, thread_sensitive=True)(
                name=name[:255],
                product_url=product_url,
                normal_price=normal_price,
                offer_price=offer_price,
                image_url=image_url,
                category=category,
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
        return item

    def _persist_offer(
        self,
        *,
        name,
        product_url,
        normal_price,
        offer_price,
        image_url,
        category,
    ):
        product, _ = Product.objects.update_or_create(
            store=self.store,
            product_url=product_url,
            defaults={
                "name": name,
                "normal_price": normal_price,
                "offer_price": offer_price,
                "image_url": image_url,
                "category": category,
                "last_updated": timezone.now(),
                "is_active": True,
            },
        )
        self._write_artifact(product)

    def close_spider(self, spider=None):
        spider = spider or self.spider
        if self.log is None:
            logger.error(
                "Scrape pipeline did not initialize; store=%s",
                spider.store_slug,
            )
            return
        return self._lifecycle_result(self._close_spider_async(spider))

    async def _close_spider_async(self, spider):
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
        await sync_to_async(self.log.save, thread_sensitive=True)(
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
            await sync_to_async(
                invalidate_catalog_cache, thread_sensitive=True
            )()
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
