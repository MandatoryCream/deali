from django.core.management.base import BaseCommand

from api.catalog import STORE_URLS
from api.models import SiteSetting, Store


class Command(BaseCommand):
    help = "Asegura que existan las tiendas Jumbo y Unimarc y la configuración base."

    def handle(self, *args, **options):
        stores = (
            ("jumbo", "Jumbo"),
            ("unimarc", "Unimarc"),
        )
        Store.objects.filter(slug="lider").update(is_active=False)
        for slug, name in stores:
            Store.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "base_url": STORE_URLS[slug],
                    "is_active": True,
                },
            )
        SiteSetting.get_solo()
        self.stdout.write(self.style.SUCCESS("Catálogo base de Deali preparado."))
