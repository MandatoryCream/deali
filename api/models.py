import uuid
from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.utils import timezone


STORE_CHOICES = (
    ("jumbo", "Jumbo"),
    ("unimarc", "Unimarc"),
)

CATEGORY_CHOICES = (
    ("Despensa", "Despensa"),
    ("Lácteos", "Lácteos"),
    ("Carnes", "Carnes"),
    ("Limpieza", "Limpieza"),
    ("Bebidas", "Bebidas"),
    ("Panadería", "Panadería"),
)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("El correo electrónico es obligatorio.")
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("El administrador debe tener is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("El administrador debe tener is_superuser=True.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "users"
        ordering = ["email"]

    def __str__(self):
        return self.email


class Store(models.Model):
    id = models.AutoField(primary_key=True)
    slug = models.SlugField(max_length=20, unique=True, choices=STORE_CHOICES)
    name = models.CharField(max_length=80, unique=True)
    base_url = models.URLField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "stores"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    store = models.ForeignKey(
        Store, on_delete=models.PROTECT, related_name="products"
    )
    name = models.CharField(max_length=255)
    normal_price = models.PositiveIntegerField()
    offer_price = models.PositiveIntegerField()
    product_url = models.URLField(max_length=500)
    image_url = models.URLField(max_length=500, blank=True, null=True)
    category = models.CharField(max_length=80, choices=CATEGORY_CHOICES)
    last_updated = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "products"
        ordering = ["-last_updated"]
        constraints = [
            models.CheckConstraint(
                condition=Q(normal_price__gt=0),
                name="ck_normal_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(offer_price__lt=models.F("normal_price")),
                name="ck_offer_lt_normal",
            ),
            models.UniqueConstraint(
                fields=["store", "product_url"],
                name="uq_product_store_url",
            ),
        ]
        indexes = [
            models.Index(fields=["store", "category"], name="idx_product_store_cat"),
            models.Index(fields=["is_active", "-last_updated"], name="idx_product_active_date"),
        ]

    @property
    def discount_amount(self):
        return self.normal_price - self.offer_price

    @property
    def discount_percentage(self):
        if self.normal_price <= 0:
            return Decimal("0.00")
        return (
            Decimal(self.discount_amount) * Decimal(100) / Decimal(self.normal_price)
        ).quantize(Decimal("0.01"))

    def __str__(self):
        return self.name


class Wishlist(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="wishlist_items"
    )
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="wishlisted_by"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "wishlist"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"], name="uq_wishlist_user_product"
            )
        ]


class CartItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="cart_items"
    )
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="cart_items"
    )
    quantity = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cart_items"
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"], name="uq_cart_user_product"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1) & Q(quantity__lte=99),
                name="ck_cart_quantity_range",
            ),
        ]

    def __str__(self):
        return f"{self.user.email} — {self.product.name} x{self.quantity}"


class ScrapeLog(models.Model):
    class Status(models.TextChoices):
        RUNNING = "RUNNING", "En curso"
        SUCCESS = "SUCCESS", "Éxito"
        PARTIAL = "PARTIAL", "Parcial"
        FAILED = "FAILED", "Fallido"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    store = models.ForeignKey(
        Store, on_delete=models.PROTECT, related_name="scrape_logs"
    )
    execution_date = models.DateTimeField(default=timezone.now)
    duration_seconds = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    items_found = models.PositiveIntegerField(default=0)
    items_saved = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=7, choices=Status.choices)
    error_trace = models.TextField(blank=True)
    blocked = models.BooleanField(default=False)

    class Meta:
        db_table = "scrape_logs"
        ordering = ["-execution_date"]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_seconds__gte=0),
                name="ck_scrape_duration_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(items_saved__lte=models.F("items_found")),
                name="ck_scrape_saved_lte_found",
            ),
            models.CheckConstraint(
                condition=~Q(status="FAILED") | ~Q(error_trace=""),
                name="ck_failed_scrape_has_error",
            ),
        ]
        indexes = [
            models.Index(fields=["store", "-execution_date"], name="idx_scrape_store_date"),
            models.Index(fields=["blocked", "-execution_date"], name="idx_scrape_blocked_date"),
        ]

    def __str__(self):
        return f"{self.store.slug} — {self.status}"


class SiteSetting(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    minimum_discount = models.PositiveSmallIntegerField(default=25)
    admin_bootstrap_complete = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "site_settings"
        constraints = [
            models.CheckConstraint(
                condition=Q(minimum_discount__gte=25)
                & Q(minimum_discount__lte=60),
                name="ck_minimum_discount_range",
            )
        ]

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        setting, _ = cls.objects.get_or_create(pk=1)
        return setting
