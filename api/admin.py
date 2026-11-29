from django.contrib import admin

from api.models import (
    CartItem,
    Product,
    ScrapeLog,
    SiteSetting,
    Store,
    User,
    Wishlist,
)


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_staff", "is_superuser", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email",)
    readonly_fields = ("password", "last_login", "created_at")


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active")
    list_filter = ("is_active",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "store",
        "normal_price",
        "offer_price",
        "category",
        "is_active",
        "last_updated",
    )
    list_filter = ("store", "category", "is_active")
    search_fields = ("name", "product_url")
    readonly_fields = ("id", "last_updated")


@admin.register(Wishlist)
class WishlistAdmin(admin.ModelAdmin):
    list_display = ("user", "product", "created_at")
    search_fields = ("user__email", "product__name")
    readonly_fields = ("id", "user", "product", "created_at")


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ("user", "product", "quantity", "updated_at")
    search_fields = ("user__email", "product__name")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(ScrapeLog)
class ScrapeLogAdmin(admin.ModelAdmin):
    list_display = (
        "store",
        "execution_date",
        "status",
        "blocked",
        "items_found",
        "items_saved",
    )
    list_filter = ("store", "status", "blocked")
    readonly_fields = tuple(field.name for field in ScrapeLog._meta.fields)


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    list_display = ("minimum_discount", "updated_at")
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not SiteSetting.objects.exists()
