from scrapers.spiders.base import BaseStoreSpider


class JumboSpider(BaseStoreSpider):
    name = "jumbo"
    store_slug = "jumbo"
    allowed_domains = ["jumbo.cl"]
    listing_url = "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC","https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=2",
    "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=3","https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=4",
    "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=5","https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=6",
    "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=7","https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=8",
    "https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=9","https://www.jumbo.cl/despensa?orderBy=OrderByBestDiscountDESC&page=10"
