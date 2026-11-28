import os
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.cache import invalidate_catalog_cache
from api.catalog import STORE_URLS
from api.models import SiteSetting, Store


class Command(BaseCommand):
    help = "Ejecuta los spiders de Jumbo y Líder y genera un único artefacto JSONL."

    def add_arguments(self, parser):
        parser.add_argument(
            "--stores",
            default="jumbo,lider",
            help="Lista separada por comas: jumbo,lider",
        )

    def handle(self, *args, **options):
        slugs = [slug.strip().lower() for slug in options["stores"].split(",")]
        if not slugs or any(slug not in {"jumbo", "lider"} for slug in slugs):
            raise CommandError("--stores solo admite jumbo y lider.")
        slugs = list(dict.fromkeys(slugs))

        for slug, name in (("jumbo", "Jumbo"), ("lider", "Líder")):
            if slug in slugs:
                Store.objects.update_or_create(
                    slug=slug,
                    defaults={
                        "name": name,
                        "base_url": STORE_URLS[slug],
                        "is_active": True,
                    },
                )
        SiteSetting.get_solo()

        settings.DEALI_SCRAPE_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        artifact_path = settings.DEALI_SCRAPE_ARTIFACT_DIR / (
            f"offers-{datetime.now().astimezone().strftime('%Y%m%d-%H%M%S')}.jsonl"
        )
        artifact_path.touch()
        os.environ["DEALI_SCRAPE_ARTIFACT_PATH"] = str(artifact_path)

        try:
            from scrapy.crawler import CrawlerProcess
            from scrapy.utils.project import get_project_settings

            from scrapers.spiders.jumbo import JumboSpider
            from scrapers.spiders.lider import LiderSpider
        except ImportError as exc:
            raise CommandError(
                "Faltan dependencias Scrapy/Playwright. Instala requirements.txt."
            ) from exc

        crawler_settings = get_project_settings()
        crawler_settings.set("DEALI_SCRAPE_MAX_PRODUCTS", settings.DEALI_SCRAPE_MAX_PRODUCTS)
        process = CrawlerProcess(crawler_settings)
        spider_by_slug = {"jumbo": JumboSpider, "lider": LiderSpider}
        for slug in slugs:
            process.crawl(spider_by_slug[slug])
        process.start()

        invalidate_catalog_cache()
        self.stdout.write(
            self.style.SUCCESS(f"Corrida terminada. Archivo consolidado: {artifact_path}")
        )
