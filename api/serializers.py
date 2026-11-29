from urllib.parse import urlparse

from rest_framework import serializers

from api.catalog import STORE_URLS, allowed_hosts
from api.models import CartItem, Product, ScrapeLog, Store, User, Wishlist


def safe_offer_url(product):
    host = (urlparse(product.product_url).hostname or "").lower()
    if any(host == allowed or host.endswith(f".{allowed}") for allowed in allowed_hosts(product.store.slug)):
        return product.product_url
    return STORE_URLS[product.store.slug]


class StoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Store
        fields = ["slug", "name"]


class OfferSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="name", read_only=True)
    original_price = serializers.IntegerField(source="normal_price", read_only=True)
    discount_amount = serializers.IntegerField(read_only=True)
    discount_percentage = serializers.DecimalField(
        max_digits=5, decimal_places=2, read_only=True
    )
    offer_url = serializers.SerializerMethodField()
    store = serializers.CharField(source="store.slug", read_only=True)
    store_name = serializers.CharField(source="store.name", read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "product_name",
            "original_price",
            "offer_price",
            "discount_amount",
            "discount_percentage",
            "offer_url",
            "image_url",
            "category",
            "store",
            "store_name",
            "last_updated",
        ]

    def get_offer_url(self, product):
        return safe_offer_url(product)


class WishlistSerializer(serializers.ModelSerializer):
    product = OfferSerializer(read_only=True)

    class Meta:
        model = Wishlist
        fields = ["id", "created_at", "product"]


class CartItemSerializer(serializers.ModelSerializer):
    product = OfferSerializer(read_only=True)
    subtotal = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            "id",
            "quantity",
            "created_at",
            "updated_at",
            "subtotal",
            "product",
        ]

    def get_subtotal(self, item):
        return item.quantity * item.product.offer_price


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "is_staff"]


class ScrapeLogSerializer(serializers.ModelSerializer):
    store = serializers.CharField(source="store.slug", read_only=True)

    class Meta:
        model = ScrapeLog
        fields = [
            "id",
            "store",
            "execution_date",
            "duration_seconds",
            "items_found",
            "items_saved",
            "status",
            "blocked",
        ]
