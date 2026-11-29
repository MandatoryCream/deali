from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management.base import BaseCommand, CommandError

from api.customer_assets import customer_asset_paths


class Command(BaseCommand):
    help = "Check that the authenticated customer catalog assets are collected."

    def handle(self, *args, **options):
        assets = customer_asset_paths()
        if assets is None:
            raise CommandError(
                "Customer catalog manifest is missing or invalid. "
                "Run `npm run build:customer` before collecting static files."
            )

        for asset_path in assets.values():
            if not asset_path:
                continue
            if not staticfiles_storage.exists(asset_path):
                raise CommandError(
                    f"Customer catalog asset {asset_path!r} is missing from "
                    "the collected static files."
                )
            try:
                staticfiles_storage.url(asset_path)
            except ValueError as exc:
                raise CommandError(
                    f"Customer catalog asset {asset_path!r} has no static URL."
                ) from exc

        self.stdout.write(self.style.SUCCESS("Customer catalog assets are ready."))
