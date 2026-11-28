import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "DealiMain.settings")
django.setup()

BOT_NAME = "deali"
SPIDER_MODULES = ["scrapers.spiders"]
NEWSPIDER_MODULE = "scrapers.spiders"
ROBOTSTXT_OBEY = True
USER_AGENT = os.getenv(
    "SCRAPER_USER_AGENT",
    "DealiOfferCatalog/1.0 (+https://github.com/; educational project)",
)
CONCURRENT_REQUESTS = 2
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_DELAY = 3.0
RANDOMIZE_DOWNLOAD_DELAY = True
DOWNLOAD_TIMEOUT = 30
RETRY_TIMES = 1
RETRY_HTTP_CODES = [500, 502, 503, 504]
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 3.0
AUTOTHROTTLE_MAX_DELAY = 10.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0
DEALI_SCRAPE_MAX_PRODUCTS = int(os.getenv("DEALI_SCRAPE_MAX_PRODUCTS", "400"))

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}
PLAYWRIGHT_BROWSER_TYPE = "chromium"
PLAYWRIGHT_LAUNCH_OPTIONS = {"headless": True}
PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT = 30000

ITEM_PIPELINES = {"scrapers.pipelines.DjangoPersistencePipeline": 300}
LOG_LEVEL = os.getenv("SCRAPER_LOG_LEVEL", "INFO")
