from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient
from scrapy.exceptions import DropItem
from scrapy.http import HtmlResponse

from api.cache import cache_get
from api.management.commands.check_scrape_window import is_scrape_window
from api.models import Product, ScrapeLog, SiteSetting, Store, User, Wishlist
from scrapers.normalization import canonical_product_url, offer_is_valid, parse_clp
from scrapers.pipelines import DjangoPersistencePipeline
from scrapers.spiders.base import extract_jsonld_products
from scrapers.spiders.jumbo import JumboSpider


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

    def test_pipeline_upserts_valid_offers_and_records_a_run(self):
        class FakeSpider:
            store_slug = "jumbo"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = DjangoPersistencePipeline()
        pipeline.open_spider(spider)
        pipeline.process_item(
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
        pipeline.close_spider(spider)
        self.assertEqual(Product.objects.filter(store=self.store).count(), 1)
        self.assertEqual(Product.objects.get(store=self.store).offer_price, 5000)
        self.assertEqual(ScrapeLog.objects.latest("execution_date").status, "SUCCESS")

    def test_pipeline_discards_under_threshold_items(self):
        class FakeSpider:
            store_slug = "jumbo"
            errors = []
            blocked = False

        spider = FakeSpider()
        pipeline = DjangoPersistencePipeline()
        pipeline.open_spider(spider)
        with self.assertRaises(DropItem):
            pipeline.process_item(
                {
                    "name": "Aceite de oliva",
                    "normal_price": 10000,
                    "offer_price": 8000,
                    "product_url": "https://www.jumbo.cl/aceite/p",
                },
                spider,
            )
        pipeline.close_spider(spider)
        self.assertEqual(Product.objects.filter(store=self.store).count(), 1)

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

    def test_spider_marks_http_challenge_as_blocked(self):
        spider = JumboSpider()
        response = HtmlResponse(
            url="https://www.jumbo.cl/ofertas",
            status=429,
            body=b"Too many requests",
        )
        self.assertEqual(spider._blocking_reason(response), "HTTP 429")


class DealiApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.jumbo = Store.objects.create(
            slug="jumbo", name="Jumbo", base_url="https://www.jumbo.cl"
        )
        self.lider = Store.objects.create(
            slug="lider", name="Líder", base_url="https://www.lider.cl"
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
        self.assertEqual(
            self.client.get("/api/offers/", {"min_discount": 90}).status_code, 400
        )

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

    def test_non_staff_cannot_open_admin_dashboard(self):
        user = User.objects.create_user("user@example.com", "Long-Password-942!")
        browser = Client()
        browser.force_login(user)
        response = browser.get("/manage/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/manage/login/", response["Location"])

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
