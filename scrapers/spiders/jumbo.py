from scrapers.spiders.base import BaseStoreSpider


class JumboSpider(BaseStoreSpider):
    name = "jumbo"
    store_slug = "jumbo"
    allowed_domains = ["jumbo.cl"]
    listing_url = "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC"