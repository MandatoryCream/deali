import json
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from asgiref.sync import async_to_sync
import httpx
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient
from scrapy.exceptions import CloseSpider, DropItem
from scrapy.http import HtmlResponse
from twisted.internet.defer import Deferred
from twisted.python.failure import Failure

from api.cache import cache_get
from api.management.commands.check_scrape_window import is_scrape_window
from api.forms import SiteSettingForm
from api.models import (
    CartItem,
    Product,
    ScrapeLog,
    SiteSetting,
    Store,
    User,
    Wishlist,
)
from scrapers.normalization import canonical_product_url, offer_is_valid, parse_clp
from scrapers.pipelines import DjangoPersistencePipeline
from scrapers.spiders.base import extract_jsonld_products
from scrapers.spiders.jumbo import JumboSpider
from scrapers.spiders.unimarc import UnimarcSpider, extract_vtex_products


class DealiDomainTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(
            slug="jumbo",
            name="Jumbo",
            base_url="https://www.jumbo.cl",
        )
        self.product = Product.objects.create(
            store=self.store,
            name="Aceite de oliva extra virgen",
            normal_price=10000,
            offer_price=5000,
            product_url="https://www.jumbo.cl/aceite/p",
            category="Despensa",
        )

    def test_clp_normalization_and_discount_threshold(self):
        self.assertEqual(parse_clp("$ 10.990"), 10990)
        self.assertTrue(offer_is_valid("10.000", "6.000", 40))
        self.assertFalse(offer_is_valid("10.000", "6.100", 40))
        self.assertIsNone(parse_clp("sin precio"))

    def test_site_setting_form_accepts_only_thresholds_between_25_and_60(self):
        for value in (25, 60):
            with self.subTest(value=value):
                self.assertTrue(
                    SiteSettingForm(data={"minimum_discount": value}).is_valid()
                )
        for value in (24, 61):
            with self.subTest(value=value):
                self.assertFalse(
                    SiteSettingForm(data={"minimum_discount": value}).is_valid()
                )

    def test_scrape_window_is_three_am_in_chile_in_both_dst_seasons(self):
        chile_summer_utc = datetime(2026, 1, 15, 6, tzinfo=ZoneInfo("UTC"))
        chile_winter_utc = datetime(2026, 7, 15, 7, tzinfo=ZoneInfo("UTC"))

        self.assertTrue(is_scrape_window(chile_summer_utc))
        self.assertTrue(is_scrape_window(chile_winter_utc))
        self.assertFalse(is_scrape_window(chile_summer_utc.replace(hour=5)))
        self.assertFalse(is_scrape_window(chile_winter_utc.replace(hour=6)))

    def test_product_urls_are_canonical_and_store_scoped(self):
        self.assertEqual(
            canonical_product_url(
                "http://jumbo.cl/p/arroz?utm_source=ad#price", "jumbo"
            ),
            "https://www.jumbo.cl/p/arroz",
        )
        self.assertIsNone(
            canonical_product_url("https://example.com/p/arroz", "jumbo")
        )

    def _pipeline(self, spider):
        crawler = SimpleNamespace(spider=spider)
        pipeline = DjangoPersistencePipeline.from_crawler(crawler)
        pipeline._uses_async_lifecycle = True
        return pipeline

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_pipeline_upserts_valid_offers_and_records_a_run(self):
        class FakeSpider:
            store_slug = "jumbo"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = self._pipeline(spider)
        async_to_sync(pipeline.open_spider)(spider)
        async_to_sync(pipeline.process_item)(
            {
                "store": "jumbo",
                "name": "Aceite de oliva extra virgen",
                "normal_price": "$10.000",
                "offer_price": "$5.000",
                "product_url": "https://www.jumbo.cl/aceite/p",
                "image_url": "",
                "category": "despensa",
            },
            spider,
        )
        async_to_sync(pipeline.close_spider)(spider)
        self.assertEqual(Product.objects.filter(store=self.store).count(), 1)
        self.assertEqual(Product.objects.get(store=self.store).offer_price, 5000)
        self.assertEqual(ScrapeLog.objects.latest("execution_date").status, "SUCCESS")

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_pipeline_discards_under_threshold_items(self):
        class FakeSpider:
            store_slug = "jumbo"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = self._pipeline(spider)
        async_to_sync(pipeline.open_spider)(spider)
        with self.assertRaises(DropItem):
            async_to_sync(pipeline.process_item)(
                {
                    "name": "Aceite de oliva",
                    "normal_price": 10000,
                    "offer_price": 8000,
                    "product_url": "https://www.jumbo.cl/aceite/p",
                },
                spider,
            )
        async_to_sync(pipeline.close_spider)(spider)
        self.assertEqual(Product.objects.filter(store=self.store).count(), 1)

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_pipeline_discards_non_food_items(self):
        class FakeSpider:
            store_slug = "jumbo"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = self._pipeline(spider)
        async_to_sync(pipeline.open_spider)(spider)
        with self.assertRaises(DropItem):
            async_to_sync(pipeline.process_item)(
                {
                    "name": "Detergente líquido 3L",
                    "normal_price": 15000,
                    "offer_price": 7500,
                    "product_url": "https://www.jumbo.cl/detergente/p",
                    "category": "Limpieza",
                },
                spider,
            )
        async_to_sync(pipeline.close_spider)(spider)
        self.assertEqual(Product.objects.filter(store=self.store).count(), 1)

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_pipeline_close_is_safe_after_open_fails(self):
        class FakeSpider:
            store_slug = "missing"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = self._pipeline(spider)
        with self.assertRaises(Store.DoesNotExist):
            async_to_sync(pipeline.open_spider)(spider)

        pipeline.close_spider(spider)

        self.assertFalse(ScrapeLog.objects.exists())

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    @patch("scrapy.crawler.CrawlerProcess")
    def test_run_scrapers_fails_when_crawlers_do_not_write_logs(
        self, crawler_process_class
    ):
        deferreds = [Deferred(), Deferred()]
        process = crawler_process_class.return_value
        process.crawl.side_effect = deferreds

        def fail_crawlers():
            for deferred in deferreds:
                deferred.errback(Failure(RuntimeError("pipeline startup failed")))

        process.start.side_effect = fail_crawlers

        with TemporaryDirectory() as output_dir:
            with override_settings(DEALI_SCRAPE_ARTIFACT_DIR=Path(output_dir)):
                with self.assertRaises(CommandError):
                    call_command("run_scrapers", stores="jumbo,unimarc")

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    @patch("scrapy.crawler.CrawlerProcess")
    def test_run_scrapers_fails_when_a_store_is_not_successful(
        self, crawler_process_class
    ):
        deferreds = [Deferred(), Deferred()]
        process = crawler_process_class.return_value
        process.crawl.side_effect = deferreds

        def finish_with_failed_logs():
            ScrapeLog.objects.create(
                store=self.store,
                status=ScrapeLog.Status.FAILED,
                error_trace="No offers parsed.",
            )
            ScrapeLog.objects.create(
                store=Store.objects.get(slug="unimarc"),
                status=ScrapeLog.Status.SUCCESS,
            )
            for deferred in deferreds:
                deferred.callback(None)

        process.start.side_effect = finish_with_failed_logs

        with TemporaryDirectory() as output_dir:
            with override_settings(DEALI_SCRAPE_ARTIFACT_DIR=Path(output_dir)):
                with self.assertRaises(CommandError):
                    call_command("run_scrapers", stores="jumbo,unimarc")

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    @patch("scrapy.crawler.CrawlerProcess")
    def test_run_scrapers_allows_blocked_store_when_another_succeeds(
        self, crawler_process_class
    ):
        deferreds = [Deferred(), Deferred()]
        process = crawler_process_class.return_value
        process.crawl.side_effect = deferreds

        def finish_with_partial_block():
            ScrapeLog.objects.create(
                store=self.store,
                status=ScrapeLog.Status.SUCCESS,
            )
            ScrapeLog.objects.create(
                store=Store.objects.get(slug="unimarc"),
                status=ScrapeLog.Status.FAILED,
                blocked=True,
                error_trace="Bloqueo detectado: HTTP 429.",
            )
            for deferred in deferreds:
                deferred.callback(None)

        process.start.side_effect = finish_with_partial_block
        output = StringIO()

        with TemporaryDirectory() as output_dir:
            with override_settings(DEALI_SCRAPE_ARTIFACT_DIR=Path(output_dir)):
                call_command(
                    "run_scrapers",
                    stores="jumbo,unimarc",
                    stdout=output,
                )

        self.assertIn("Corrida terminada.", output.getvalue())

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    @patch("scrapy.crawler.CrawlerProcess")
    def test_run_scrapers_succeeds_when_both_stores_report_success(
        self, crawler_process_class
    ):
        deferreds = [Deferred(), Deferred()]
        process = crawler_process_class.return_value
        process.crawl.side_effect = deferreds

        def finish_successfully():
            ScrapeLog.objects.create(
                store=self.store,
                status=ScrapeLog.Status.SUCCESS,
            )
            ScrapeLog.objects.create(
                store=Store.objects.get(slug="unimarc"),
                status=ScrapeLog.Status.SUCCESS,
            )
            for deferred in deferreds:
                deferred.callback(None)

        process.start.side_effect = finish_successfully
        output = StringIO()

        with TemporaryDirectory() as output_dir:
            with override_settings(DEALI_SCRAPE_ARTIFACT_DIR=Path(output_dir)):
                call_command(
                    "run_scrapers",
                    stores="jumbo,unimarc",
                    stdout=output,
                )

        self.assertIn("Corrida terminada.", output.getvalue())

    def test_jsonld_parser_reads_regular_and_offer_prices(self):
        html = """
        <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "Arroz grano largo",
          "url": "/p/arroz",
          "image": "https://www.jumbo.cl/media/arroz.jpg",
          "category": "Despensa",
          "offers": {
            "@type": "Offer",
            "price": "5000",
            "priceSpecification": {"priceType": "https://schema.org/ListPrice", "price": "10000"}
          }
        }
        </script>
        """
        response = HtmlResponse(
            url="https://www.jumbo.cl/ofertas",
            body=html.encode(),
            encoding="utf-8",
        )
        items = list(extract_jsonld_products(response, "jumbo"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["normal_price"], 10000)
        self.assertEqual(items[0]["offer_price"], 5000)

    def test_jsonld_parser_normalizes_products_for_both_stores(self):
        html = """
        <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "Arroz grano largo",
          "url": "/p/arroz",
          "offers": {
            "@type": "Offer",
            "price": "5000",
            "priceSpecification": {"priceType": "ListPrice", "price": "10000"}
          }
        }
        </script>
        """
        for spider_class, expected_url in (
            (JumboSpider, "https://www.jumbo.cl/p/arroz"),
            (UnimarcSpider, "https://www.unimarc.cl/p/arroz"),
        ):
            spider = spider_class()
            response = HtmlResponse(
                url=spider.listing_url,
                body=html.encode(),
                encoding="utf-8",
            )

            items = list(extract_jsonld_products(response, spider.store_slug))

            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["product_url"], expected_url)
            self.assertEqual(items[0]["normal_price"], 10000)
            self.assertEqual(items[0]["offer_price"], 5000)

    def test_jsonld_parser_reads_itemlist_products_and_strikethrough_prices(self):
        html = """
        <script type="application/ld+json">
        {
          "@type": "ItemList",
          "itemListElement": [{
            "@type": "ListItem",
            "item": {
              "@type": "Product",
              "name": "Arroz grano largo",
              "url": "/p/arroz",
              "offers": {
                "@type": "Offer",
                "price": "5000",
                "priceSpecification": {
                  "@type": "UnitPriceSpecification",
                  "priceType": "https://schema.org/StrikethroughPrice",
                  "price": "10000"
                }
              }
            }
          }]
        }
        </script>
        """
        response = HtmlResponse(
            url="https://www.jumbo.cl/jumbo-ofertas",
            body=html.encode(),
            encoding="utf-8",
        )

        items = list(extract_jsonld_products(response, "jumbo"))

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["normal_price"], 10000)
        self.assertEqual(items[0]["offer_price"], 5000)
        self.assertEqual(items[0]["product_url"], "https://www.jumbo.cl/p/arroz")

    def test_unimarc_vtex_parser_reads_server_rendered_products(self):
        html = """
        <script id="__NEXT_DATA__" type="application/json">
        {
          "props": {
            "pageProps": {
              "products": [{
                "name": "Panchitos Pancho Villa BBQ chipotle 100 g",
                "sku": "92143",
                "slug": "/panchito-bbq-chipotle-pancho-villa-100gr/p",
                "priceDetail": {
                  "listPrice": "$1.890",
                  "discountPrice": "$1.000",
                  "discountPercentage": 47
                },
                "images": ["https://unimarc.vtexassets.com/arquivos/product.jpg"],
                "categories": ["/Despensa/Cóctel y snacks/"],
                "categorySlug": "despensa/coctel-y-snacks/snack"
              }]
            }
          }
        }
        </script>
        """
        response = HtmlResponse(
            url=UnimarcSpider.listing_url,
            body=html.encode(),
            encoding="utf-8",
        )

        products = list(extract_vtex_products(response))

        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["normal_price"], 1890)
        self.assertEqual(products[0]["offer_price"], 1000)
        self.assertEqual(
            products[0]["product_url"],
            "https://www.unimarc.cl/product/panchito-bbq-chipotle-pancho-villa-100gr",
        )
        self.assertEqual(
            products[0]["image_url"],
            "https://unimarc.vtexassets.com/arquivos/product.jpg",
        )

    def test_unimarc_spider_uses_vtex_data_to_paginate_and_deduplicates(self):
        html = """
        <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "Arroz",
          "url": "/product/arroz",
          "offers": {
            "@type": "Offer",
            "price": "1000",
            "priceSpecification": {
              "priceType": "ListPrice",
              "price": "2000"
            }
          }
        }
        </script>
        <script id="__NEXT_DATA__" type="application/json">
        {
          "props": {
            "pageProps": {
              "products": [{
                "name": "Arroz",
                "slug": "/arroz/p",
                "priceDetail": {"listPrice": "$2.000", "discountPrice": "$1.000"},
                "images": [],
                "categories": ["/Despensa/"]
              }]
            }
          }
        }
        </script>
        """
        spider = UnimarcSpider()
        request = HtmlResponse(
            url=spider.listing_url,
            body=html.encode(),
            encoding="utf-8",
        ).request
        response = HtmlResponse(
            url=spider.listing_url,
            body=html.encode(),
            encoding="utf-8",
            request=request,
        )

        output = list(spider.parse(response))
        items = [item for item in output if hasattr(item, "fields")]
        requests = [item for item in output if hasattr(item, "url")]

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["product_url"], "https://www.unimarc.cl/product/arroz")
        self.assertEqual(len(requests), 1)
        self.assertIn("page=2", requests[0].url)

    def test_spider_respects_max_products_for_vtex_listing_data(self):
        html = """
        <script id="__NEXT_DATA__" type="application/json">
        {
          "props": {
            "pageProps": {
              "products": [
                {
                  "name": "Arroz",
                  "slug": "/arroz/p",
                  "priceDetail": {"listPrice": "$2.000", "discountPrice": "$1.000"},
                  "images": [],
                  "categories": ["/Despensa/"]
                },
                {
                  "name": "Fideos",
                  "slug": "/fideos/p",
                  "priceDetail": {"listPrice": "$2.000", "discountPrice": "$1.000"},
                  "images": [],
                  "categories": ["/Despensa/"]
                }
              ]
            }
          }
        }
        </script>
        """
        spider = UnimarcSpider()
        spider.max_products = 1
        response = HtmlResponse(
            url=spider.listing_url,
            body=html.encode(),
            encoding="utf-8",
        )

        output = list(spider.parse(response))

        self.assertEqual(len([item for item in output if hasattr(item, "fields")]), 1)
    def test_spider_marks_http_challenge_as_blocked(self):
        spider = JumboSpider()
        response = HtmlResponse(
            url="https://www.jumbo.cl/ofertas",
            status=429,
            body=b"Too many requests",
        )
        self.assertEqual(spider._blocking_reason(response), "HTTP 429")

    def test_spider_marks_robot_or_human_challenge_as_blocked(self):
        spider = UnimarcSpider()
        response = HtmlResponse(
            url="https://www.unimarc.cl/",
            body=b"<html><title>Robot or human?</title></html>",
            encoding="utf-8",
        )

        self.assertTrue(spider._blocking_reason(response))

    def test_spider_ignores_challenge_marker_inside_script(self):
        spider = UnimarcSpider()
        response = HtmlResponse(
            url="https://www.unimarc.cl/category/despensa",
            body=(
                b"<html><head><title>Despensa | Unimarc</title></head>"
                b"<body><script src='https://example.test/recaptcha.js'></script>"
                b"<p>Ofertas disponibles</p></body></html>"
            ),
            encoding="utf-8",
        )

        self.assertFalse(spider._blocking_reason(response))

    def test_spider_does_not_classify_plain_403_access_denied_as_antibot(self):
        spider = UnimarcSpider()
        response = HtmlResponse(
            url="https://www.unimarc.cl/",
            status=403,
            body=b"<html><title>Access Denied</title></html>",
            encoding="utf-8",
        )

        self.assertFalse(spider._blocking_reason(response))
        with self.assertRaises(CloseSpider):
            list(spider.parse(response))
        self.assertFalse(spider.blocked)
        self.assertIn("HTTP 403", spider.errors[0])

    def test_spider_request_failure_records_diagnostic_message(self):
        spider = JumboSpider()
        spider.request_failed(Failure(RuntimeError("Browser launch failed")))

        self.assertIn("Browser launch failed", spider.errors[0])

    def test_spider_follows_pagination_up_to_max_pages(self):
        spider = JumboSpider()
        spider.max_pages = 3
        html = """
        <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "Arroz",
          "url": "/p/arroz",
          "offers": {"@type": "Offer", "price": "5000", "priceSpecification": {"priceType": "ListPrice", "price": "10000"}}
        }
        </script>
        """
        resp_p1 = HtmlResponse(
            url="https://www.jumbo.cl/despensa",
            body=html.encode(),
            encoding="utf-8",
            request=None,
        )
        outputs_p1 = list(spider.parse(resp_p1))
        next_reqs_p1 = [r for r in outputs_p1 if hasattr(r, "url") and "page=2" in r.url]
        self.assertEqual(len(next_reqs_p1), 1)
        self.assertEqual(next_reqs_p1[0].meta["page_num"], 2)

        resp_p3 = HtmlResponse(
            url="https://www.jumbo.cl/despensa?page=3",
            body=html.encode(),
            encoding="utf-8",
            request=next_reqs_p1[0],
        )
        resp_p3.meta["page_num"] = 3
        outputs_p3 = list(spider.parse(resp_p3))
        next_reqs_p3 = [r for r in outputs_p3 if hasattr(r, "url") and "page=4" in r.url]
        self.assertEqual(len(next_reqs_p3), 0)


class DealiApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.jumbo = Store.objects.create(
            slug="jumbo", name="Jumbo", base_url="https://www.jumbo.cl"
        )
        self.unimarc, _ = Store.objects.get_or_create(
            slug="unimarc",
            defaults={"name": "Unimarc", "base_url": "https://www.unimarc.cl"},
        )
        self.offer = Product.objects.create(
            store=self.jumbo,
            name="Detergente",
            normal_price=10000,
            offer_price=5000,
            product_url="https://www.jumbo.cl/p/detergente",
            category="Limpieza",
        )
        SiteSetting.get_solo()

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_catalog_filters_and_paginates_without_redis(self):
        response = self.client.get(
            "/api/offers/",
            {"store": "jumbo", "category": "Limpieza", "min_discount": 40},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["data"][0]["product_name"], "Detergente")

    def test_catalog_rejects_invalid_store_and_threshold(self):
        self.assertEqual(
            self.client.get("/api/offers/", {"store": "other"}).status_code, 400
        )
        for minimum in (24, 61):
            with self.subTest(minimum=minimum):
                self.assertEqual(
                    self.client.get(
                        "/api/offers/",
                        {"min_discount": minimum},
                    ).status_code,
                    400,
                )

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_catalog_accepts_threshold_range_endpoints(self):
        for minimum in (25, 60):
            with self.subTest(minimum=minimum):
                response = self.client.get(
                    "/api/offers/",
                    {"min_discount": minimum},
                )
                self.assertEqual(response.status_code, 200)

    @override_settings(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    def test_catalog_defaults_to_25_percent_minimum_discount(self):
        response = self.client.get("/api/offers/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["minimum_discount"], 25)

    def test_wishlist_is_private_to_authenticated_owner(self):
        owner = User.objects.create_user("owner@example.com", "Long-Password-942!")
        other = User.objects.create_user("other@example.com", "Long-Password-942!")
        self.client.force_authenticate(user=owner)
        response = self.client.post(
            "/api/wishlist/", {"product_id": str(self.offer.id)}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get("/api/wishlist/").data["data"], [])
        self.assertEqual(
            self.client.delete(f"/api/wishlist/{self.offer.id}/").status_code, 404
        )
        self.assertEqual(Wishlist.objects.count(), 1)

    def test_cart_is_private_and_supports_quantity_updates(self):
        owner = User.objects.create_user("cart-owner@example.com", "Long-Password-942!")
        other = User.objects.create_user("cart-other@example.com", "Long-Password-942!")

        self.client.force_authenticate(user=owner)
        response = self.client.post(
            "/api/cart/",
            {"product_id": str(self.offer.id), "quantity": 2},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["item"]["quantity"], 2)

        response = self.client.post(
            "/api/cart/",
            {"product_id": str(self.offer.id), "quantity": 3},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["item"]["quantity"], 5)

        response = self.client.patch(
            f"/api/cart/{self.offer.id}/", {"quantity": 4}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["item"]["quantity"], 4)

        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get("/api/cart/").data["data"], [])
        self.assertEqual(
            self.client.patch(
                f"/api/cart/{self.offer.id}/", {"quantity": 1}, format="json"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/api/cart/{self.offer.id}/").status_code, 404
        )

        self.client.force_authenticate(user=owner)
        response = self.client.get("/api/cart/")
        self.assertEqual(response.data["count"], 4)
        self.assertEqual(response.data["subtotal"], self.offer.offer_price * 4)
        self.assertEqual(response.data["savings"], self.offer.discount_amount * 4)

        self.assertEqual(
            self.client.delete(f"/api/cart/{self.offer.id}/").status_code, 200
        )
        self.assertFalse(CartItem.objects.filter(user=owner).exists())

    def test_cart_rejects_invalid_quantities_and_inactive_products(self):
        owner = User.objects.create_user("cart-quantity@example.com", "Long-Password-942!")
        self.client.force_authenticate(user=owner)

        for quantity in (0, 100, "many", True, 1.5):
            with self.subTest(quantity=quantity):
                response = self.client.post(
                    "/api/cart/",
                    {"product_id": str(self.offer.id), "quantity": quantity},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)

        self.client.post(
            "/api/cart/",
            {"product_id": str(self.offer.id), "quantity": 1},
            format="json",
        )
        self.assertEqual(
            self.client.patch(
                f"/api/cart/{self.offer.id}/", {"quantity": 0}, format="json"
            ).status_code,
            400,
        )

        self.offer.is_active = False
        self.offer.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                "/api/cart/",
                {"product_id": str(self.offer.id), "quantity": 1},
                format="json",
            ).status_code,
            404,
        )

    def test_cart_does_not_silently_cap_additions_over_99(self):
        owner = User.objects.create_user("cart-limit@example.com", "Long-Password-942!")
        self.client.force_authenticate(user=owner)
        CartItem.objects.create(user=owner, product=self.offer, quantity=99)

        response = self.client.post(
            "/api/cart/",
            {"product_id": str(self.offer.id), "quantity": 1},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            CartItem.objects.get(user=owner, product=self.offer).quantity,
            99,
        )

    def test_cart_requires_authentication(self):
        response = APIClient().get("/api/cart/")
        self.assertIn(response.status_code, (401, 403))

    def test_cart_can_be_cleared(self):
        owner = User.objects.create_user("cart-clear@example.com", "Long-Password-942!")
        self.client.force_authenticate(user=owner)
        self.client.post(
            "/api/cart/",
            {"product_id": str(self.offer.id), "quantity": 2},
            format="json",
        )

        response = self.client.delete("/api/cart/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["deleted"], 1)
        self.assertFalse(CartItem.objects.filter(user=owner).exists())

    def test_registration_creates_a_non_admin_account(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "email": "new@example.com",
                "password": "Long-Password-942!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(User.objects.get(email="new@example.com").is_staff)

    def test_anonymous_account_redirects_to_existing_login_page(self):
        response = self.client.get("/cuenta/")

        self.assertRedirects(response, "/cuenta/login/?next=/cuenta/")

    def test_anonymous_manager_redirects_to_staff_login_page(self):
        response = self.client.get("/manage/")

        self.assertRedirects(response, "/manage/login/?next=/manage/")

    def test_non_staff_cannot_open_admin_dashboard(self):
        user = User.objects.create_user("user@example.com", "Long-Password-942!")
        browser = Client()
        browser.force_login(user)
        response = browser.get("/manage/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/manage/login/", response["Location"])

    def test_account_login_redirects_to_the_authenticated_catalog(self):
        User.objects.create_user("client@example.com", "Long-Password-942!")

        response = Client().post(
            "/cuenta/login/",
            {
                "username": "client@example.com",
                "password": "Long-Password-942!",
                "next": "/manage/",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/cuenta/")

    def test_account_login_page_keeps_staff_access_separate(self):
        response = Client().get("/cuenta/login/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CUENTA DE CLIENTE")
        self.assertContains(response, "Acceso para administración")
        self.assertContains(response, "/manage/login/")

    @override_settings(DEALI_FRONTEND_URL="https://example.test/deali/")
    def test_account_logout_redirects_to_the_public_catalog(self):
        user = User.objects.create_user("logout@example.com", "Long-Password-942!")
        browser = Client()
        browser.force_login(user)

        response = browser.post("/cuenta/salir/")

        self.assertRedirects(
            response,
            "https://example.test/deali/",
            fetch_redirect_response=False,
        )
        self.assertNotIn("_auth_user_id", browser.session)

    def test_staff_logout_redirects_to_the_staff_login(self):
        staff = User.objects.create_user(
            "staff-logout@example.com",
            "Long-Password-942!",
            is_staff=True,
        )
        browser = Client()
        browser.force_login(staff)

        response = browser.post("/manage/logout/")

        self.assertRedirects(response, "/manage/login/")

    @override_settings(DEALI_FRONTEND_URL="https://example.test/deali/")
    def test_backend_root_redirects_to_the_public_catalog(self):
        response = Client().get("/")

        self.assertRedirects(
            response,
            "https://example.test/deali/",
            fetch_redirect_response=False,
        )

    def test_authenticated_account_serves_the_customer_spa(self):
        user = User.objects.create_user("spa@example.com", "Long-Password-942!")
        browser = Client()
        browser.force_login(user)

        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "src/main.tsx": {
                            "file": "assets/main-test.js",
                            "css": ["assets/main-test.css"],
                            "isEntry": True,
                        }
                    }
                ),
                encoding="utf-8",
            )
            with override_settings(DEALI_CUSTOMER_MANIFEST=manifest):
                response = browser.get("/cuenta/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "window.__DEALI_AUTH_MODE__ = true")
        self.assertContains(response, "/static/customer/assets/main-test.js")
        self.assertContains(response, "/static/customer/assets/main-test.css")

    def test_authenticated_account_reports_a_missing_customer_build(self):
        user = User.objects.create_user("spa-missing@example.com", "Long-Password-942!")
        browser = Client()
        browser.force_login(user)

        with TemporaryDirectory() as directory:
            missing_manifest = Path(directory) / "missing.json"
            with override_settings(DEALI_CUSTOMER_MANIFEST=missing_manifest):
                response = browser.get("/cuenta/")

        self.assertEqual(response.status_code, 503)
        self.assertContains(
            response,
            "Tu cuenta y tus datos siguen guardados;",
            status_code=503,
        )

    def test_customer_asset_check_rejects_a_missing_manifest(self):
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "missing.json"
            with override_settings(DEALI_CUSTOMER_MANIFEST=manifest):
                with self.assertRaisesRegex(
                    CommandError,
                    "Customer catalog manifest is missing or invalid",
                ):
                    call_command("check_customer_assets")

    def test_customer_asset_check_rejects_missing_collected_files(self):
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "src/main.tsx": {
                            "file": "assets/main-test.js",
                            "css": ["assets/main-test.css"],
                            "isEntry": True,
                        }
                    }
                ),
                encoding="utf-8",
            )
            with override_settings(DEALI_CUSTOMER_MANIFEST=manifest):
                with patch(
                    "api.management.commands.check_customer_assets."
                    "staticfiles_storage.exists",
                    return_value=False,
                ):
                    with self.assertRaisesRegex(
                        CommandError,
                        "Customer catalog asset 'customer/assets/main-test.js'",
                    ):
                        call_command("check_customer_assets")

    @override_settings(DEALI_ADMIN_SETUP_TOKEN="one-time-secret-for-test")
    def test_admin_setup_creates_superuser_and_starts_admin_session_once(self):
        browser = Client()
        setup_page = browser.get("/manage/setup/")
        self.assertEqual(setup_page.status_code, 200)
        self.assertIn("no-store", setup_page["Cache-Control"])

        response = browser.post(
            "/manage/setup/",
            {
                "email": "first-admin@example.com",
                "password": "Long-Password-942!",
                "confirm_password": "Long-Password-942!",
                "setup_token": "one-time-secret-for-test",
            },
        )

        self.assertRedirects(response, "/manage/")
        admin = User.objects.get(email="first-admin@example.com")
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertEqual(browser.get("/manage/").status_code, 200)
        self.assertEqual(browser.get("/manage/setup/").status_code, 404)

        collaborator = User.objects.create_user(
            "collaborator@example.com",
            "Long-Password-942!",
        )
        response = browser.post(
            f"/manage/users/{collaborator.id}/",
            {"action": "toggle-admin"},
        )

        self.assertRedirects(response, "/manage/users/")
        collaborator.refresh_from_db()
        self.assertTrue(collaborator.is_staff)
        self.assertFalse(collaborator.is_superuser)

    @override_settings(DEALI_ADMIN_SETUP_TOKEN="one-time-secret-for-test")
    def test_admin_setup_can_promote_an_existing_registered_account(self):
        account = User.objects.create_user(
            "existing-admin@example.com",
            "Old-Password-942!",
        )
        response = Client().post(
            "/manage/setup/",
            {
                "email": account.email,
                "password": "Long-Password-942!",
                "confirm_password": "Long-Password-942!",
                "setup_token": "one-time-secret-for-test",
            },
        )

        self.assertRedirects(response, "/manage/")
        account.refresh_from_db()
        self.assertTrue(account.is_staff)
        self.assertTrue(account.is_superuser)
        self.assertTrue(account.check_password("Long-Password-942!"))

    @override_settings(DEALI_ADMIN_SETUP_TOKEN="one-time-secret-for-test")
    def test_admin_setup_rejects_wrong_token_without_creating_account(self):
        response = Client().post(
            "/manage/setup/",
            {
                "email": "attacker@example.com",
                "password": "Long-Password-942!",
                "confirm_password": "Long-Password-942!",
                "setup_token": "wrong-token",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="attacker@example.com").exists())

    @override_settings(DEALI_ADMIN_SETUP_TOKEN="")
    def test_admin_setup_is_unavailable_without_bootstrap_token(self):
        response = Client().get("/manage/setup/")

        self.assertEqual(response.status_code, 404)

    def test_scrape_alert_is_only_visible_to_staff_and_recent_blocks(self):
        browser = Client()
        staff_user = User.objects.create_user(
            "staff@example.com",
            "Long-Password-942!",
            is_staff=True,
        )
        ScrapeLog.objects.create(
            store=self.jumbo,
            status=ScrapeLog.Status.FAILED,
            blocked=True,
            error_trace="HTTP 429",
        )

        self.assertEqual(browser.get("/manage/scrapes/alerts/").status_code, 302)
        browser.force_login(staff_user)
        response = browser.get("/manage/scrapes/alerts/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["store"], "Jumbo")
        self.assertTrue(response.json()["blocked"])
        self.assertContains(browser.get("/manage/scrapes/"), 'aria-live="polite"')

    @override_settings(UPSTASH_REDIS_REST_URL="https://redis.example", UPSTASH_REDIS_REST_TOKEN="token")
    def test_redis_failure_falls_back_to_database(self):
        with patch("api.cache.httpx.post", side_effect=httpx.ConnectError("unavailable")):
            self.assertIsNone(cache_get("catalog:test"))
