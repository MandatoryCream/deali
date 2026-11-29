from scrapers.spiders.base import BaseStoreSpider


class UnimarcSpider(BaseStoreSpider):
    name = "unimarc"
    store_slug = "unimarc"
    allowed_domains = ["unimarc.cl"]
    listing_url = "https://www.unimarc.cl/category/despensa"
