import scrapy


class RawOffer(scrapy.Item):
    store = scrapy.Field()
    name = scrapy.Field()
    normal_price = scrapy.Field()
    offer_price = scrapy.Field()
    product_url = scrapy.Field()
    image_url = scrapy.Field()
    category = scrapy.Field()
