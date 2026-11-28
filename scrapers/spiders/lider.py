from scrapers.spiders.base import BaseStoreSpider


class LiderSpider(BaseStoreSpider):
    name = "lider"
    store_slug = "lider"
    allowed_domains = ["lider.cl"]
    listing_url = "https://www.lider.cl/"
