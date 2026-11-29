import logging
import os
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from api.catalog import STORE_URLS
from api.models import ScrapeLog, SiteSetting, Store

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Ejecuta los spiders de Jumbo y Unimarc y genera un único artefacto JSONL."

    def add_arguments(self, parser):
        parser.add_argument(
            "--stores",
            default="jumbo,unimarc",
            help="Lista separada por comas: jumbo,unimarc",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Exige estado SUCCESS en todas las tiendas solicitadas, incluso si alguna reporta bloqueo.",
        )

    def handle(self, *args, **options):
        slugs = [slug.strip().lower() for slug in options["stores"].split(",")]
        if not slugs or any(slug not in {"jumbo", "unimarc"} for slug in slugs):
            raise CommandError("--stores solo admite jumbo y unimarc.")
        slugs = list(dict.fromkeys(slugs))

        for slug, name in (("jumbo", "Jumbo"), ("unimarc", "Unimarc")):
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

        try:
            from scrapy.crawler import CrawlerProcess
            from scrapy.utils.project import get_project_settings

            from scrapers.spiders.jumbo import JumboSpider
            from scrapers.spiders.unimarc import UnimarcSpider
        except ImportError as exc:
            raise CommandError(
                "Faltan dependencias Scrapy/Playwright. Instala requirements.txt."
            ) from exc

        crawler_settings = get_project_settings()
        crawler_settings.set("DEALI_SCRAPE_MAX_PRODUCTS", settings.DEALI_SCRAPE_MAX_PRODUCTS)
        process = CrawlerProcess(crawler_settings)
        spider_by_slug = {"jumbo": JumboSpider, "unimarc": UnimarcSpider}
        crawler_failures = {}
        for slug in slugs:
            deferred = process.crawl(spider_by_slug[slug])
            deferred.addErrback(
                lambda failure, store_slug=slug: self._record_crawler_failure(
                    crawler_failures, store_slug, failure
                )
            )

        run_started_at = timezone.now()
        previous_artifact_path = os.environ.get("DEALI_SCRAPE_ARTIFACT_PATH")
        os.environ["DEALI_SCRAPE_ARTIFACT_PATH"] = str(artifact_path)
        try:
            process.start()
        finally:
            if previous_artifact_path is not None:
                os.environ["DEALI_SCRAPE_ARTIFACT_PATH"] = previous_artifact_path
            else:
                os.environ.pop("DEALI_SCRAPE_ARTIFACT_PATH", None)

        run_logs = (
            ScrapeLog.objects.filter(
                store__slug__in=slugs,
                execution_date__gte=run_started_at,
            )
            .select_related("store")
            .order_by("execution_date")
        )
        log_by_store = {log.store.slug: log for log in run_logs}
        strict = bool(options.get("strict"))
        success_count = sum(
            1
            for slug in slugs
            if slug in log_by_store
            and log_by_store[slug].status == ScrapeLog.Status.SUCCESS
        )
        failures = []
        warnings = []
        for slug in slugs:
            if slug in crawler_failures:
                failures.append(f"{slug}: error del crawler ({crawler_failures[slug]}).")
            log = log_by_store.get(slug)
            if log is None:
                failures.append(f"{slug}: no se registró una bitácora.")
            elif log.status != ScrapeLog.Status.SUCCESS:
                if not strict and log.blocked and success_count > 0:
                    warnings.append(f"{slug}: bloqueado por el sitio (estado {log.status}).")
                else:
                    failures.append(f"{slug}: estado {log.status}.")
        for warning in warnings:
            self.stdout.write(self.style.WARNING(warning))
        if failures:
            raise CommandError(
                "Scraping terminó con errores: " + " ".join(failures)
            )

        self.stdout.write(
            self.style.SUCCESS(f"Corrida terminada. Archivo consolidado: {artifact_path}")
        )

    @staticmethod
    def _record_crawler_failure(crawler_failures, store_slug, failure):
        error_type = getattr(getattr(failure, "type", None), "__name__", "UnknownError")
        crawler_failures[store_slug] = error_type
        logger.error(
            "Scraper crawler failed; store=%s error=%s",
            store_slug,
            error_type,
        )
