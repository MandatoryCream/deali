import os
from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand


CHILE_TIME_ZONE = ZoneInfo("America/Santiago")


def is_scrape_window(instant):
    return instant.astimezone(CHILE_TIME_ZONE).hour == 3


class Command(BaseCommand):
    help = "Indica si la hora local de Chile continental corresponde a las 03:00."

    def handle(self, *args, **options):
        due = is_scrape_window(datetime.now(ZoneInfo("UTC")))
        github_output = os.environ.get("GITHUB_OUTPUT")
        if github_output:
            with open(github_output, "a", encoding="utf-8") as output:
                output.write(f"should_run={str(due).lower()}\n")
        self.stdout.write(f"should_run={str(due).lower()}")
