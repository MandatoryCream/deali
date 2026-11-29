import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import ExpressionWrapper, F, FloatField, Value
from django.db.models.functions import Cast
from django.middleware.csrf import get_token
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.cache import build_catalog_cache_key, cache_get, cache_set
from api.catalog import normalize_category, normalize_store_slug
from api.models import CartItem, Product, SiteSetting, Store, User, Wishlist
from api.serializers import (
    CartItemSerializer,
    OfferSerializer,
    StoreSerializer,
    UserSerializer,
    WishlistSerializer,
)

logger = logging.getLogger(__name__)
SORT_OPTIONS = {"discount_desc", "savings_desc", "price_asc", "price_desc"}
CATEGORIES = [label for label, _ in Product._meta.get_field("category").choices]


class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok", "service": "deali-api"})


class OfferListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        params = request.query_params
        search = (params.get("search") or "").strip()[:100]
        store = normalize_store_slug(params.get("store") or params.get("store_slug"))
        raw_store = (params.get("store") or params.get("store_slug") or "").strip()
        if raw_store and not store:
            return Response({"detail": "Supermercado no válido."}, status=400)

        raw_category = (params.get("category") or params.get("category_slug") or "").strip()
        category = normalize_category(raw_category)
        if raw_category and not category:
            return Response({"detail": "Categoría no válida."}, status=400)

        try:
            minimum = Decimal(str(params.get("min_discount", SiteSetting.get_solo().minimum_discount)))
        except (InvalidOperation, ValueError):
            return Response({"detail": "El descuento mínimo debe ser numérico."}, status=400)
        if minimum < 25 or minimum > 60:
            return Response({"detail": "El descuento mínimo debe estar entre 25 y 60."}, status=400)

        sort_by = (params.get("sort") or "discount_desc").strip()
        if sort_by not in SORT_OPTIONS:
            return Response({"detail": "Orden no válido."}, status=400)
        try:
            page = max(1, int(params.get("page", 1)))
            page_size = min(100, max(1, int(params.get("page_size", 40))))
        except (TypeError, ValueError):
            return Response({"detail": "Paginación no válida."}, status=400)

        cache_key = build_catalog_cache_key(
            store=store,
            category=category,
            min_discount=minimum,
            sort_by=sort_by,
            page=page,
            page_size=page_size,
            search=search,
        )
        cached = cache_get(cache_key)
        if cached is not None:
            return Response(cached)

        discount_expression = ExpressionWrapper(
            Cast(F("normal_price") - F("offer_price"), FloatField())
            * Value(100.0)
            / Cast(F("normal_price"), FloatField()),
            output_field=FloatField(),
        )
        offers = (
            Product.objects.select_related("store")
            .annotate(discount_pct_calc=discount_expression)
            .filter(
                is_active=True,
                store__is_active=True,
                discount_pct_calc__gte=float(minimum),
            )
        )
        if search:
            offers = offers.filter(name__icontains=search)
        if store:
            offers = offers.filter(store__slug=store)
        if category:
            offers = offers.filter(category=category)

        if sort_by == "price_asc":
            offers = offers.order_by("offer_price")
        elif sort_by == "price_desc":
            offers = offers.order_by("-offer_price")
        elif sort_by == "savings_desc":
            offers = offers.order_by(
                (F("normal_price") - F("offer_price")).desc(),
                "-discount_pct_calc",
            )
        else:
            offers = offers.order_by("-discount_pct_calc", "-last_updated")

        count = offers.count()
        offset = (page - 1) * page_size
        data = OfferSerializer(offers[offset : offset + page_size], many=True).data
        payload = {
            "data": data,
            "count": count,
            "page": page,
            "page_size": page_size,
            "minimum_discount": float(minimum),
        }
        cache_set(cache_key, payload)
        return Response(payload)


class StoreListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        stores = Store.objects.filter(is_active=True)
        return Response(StoreSerializer(stores, many=True).data)


class CategoryListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response([{"label": label, "value": label} for label in CATEGORIES])


class CsrfView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        password = request.data.get("password", "")
        if not email or "@" not in email:
            return Response({"detail": "Ingresa un correo válido."}, status=400)
        if User.objects.filter(email__iexact=email).exists():
            return Response({"detail": "Ese correo ya está registrado."}, status=400)
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=400)

        user = User.objects.create_user(email=email, password=password)
        login(request, user)
        logger.info("User registration completed.")
        return Response({"user": UserSerializer(user).data}, status=201)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        user = authenticate(
            request,
            username=email,
            password=request.data.get("password", ""),
        )
        if user is None:
            return Response({"detail": "Correo o contraseña incorrectos."}, status=401)
        if not user.is_active:
            return Response({"detail": "La cuenta está desactivada."}, status=403)
        login(request, user)
        return Response({"user": UserSerializer(user).data})


class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        logout(request)
        return Response(
            {
                "detail": "Sesión cerrada.",
                "redirect_url": settings.DEALI_FRONTEND_URL or "/",
            }
        )


class MeView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        return Response(
            {
                "user": UserSerializer(user).data if user.is_authenticated else None,
                "public_site_url": settings.DEALI_FRONTEND_URL or "/",
            }
        )


class WishlistListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        items = (
            Wishlist.objects.filter(user=request.user)
            .select_related("product", "product__store")
            .order_by("-created_at")
        )
        return Response({"data": WishlistSerializer(items, many=True).data})

    def post(self, request):
        product_id = request.data.get("product_id")
        try:
            product = Product.objects.get(id=product_id, is_active=True)
        except (Product.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Oferta no encontrada."}, status=404)
        item, created = Wishlist.objects.get_or_create(
            user=request.user, product=product
        )
        return Response(
            {"created": created, "item": WishlistSerializer(item).data},
            status=201 if created else 200,
        )


class WishlistDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, product_id):
        deleted, _ = Wishlist.objects.filter(
            user=request.user, product_id=product_id
        ).delete()
        if not deleted:
            return Response({"detail": "La oferta no estaba en tus favoritos."}, status=404)
        return Response({"deleted": True})


class CartView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def parse_quantity(value):
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value if 1 <= value <= 99 else None

    @staticmethod
    def build_payload(user):
        items = list(
            CartItem.objects.filter(user=user)
            .select_related("product", "product__store")
            .order_by("-updated_at")
        )
        return {
            "data": CartItemSerializer(items, many=True).data,
            "count": sum(item.quantity for item in items),
            "items_count": len(items),
            "subtotal": sum(
                item.quantity * item.product.offer_price for item in items
            ),
            "savings": sum(
                item.quantity * item.product.discount_amount for item in items
            ),
        }

    def get(self, request):
        return Response(self.build_payload(request.user))

    def post(self, request):
        product_id = request.data.get("product_id")
        try:
            product = Product.objects.get(id=product_id, is_active=True)
        except (Product.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Oferta no encontrada."}, status=404)

        quantity = self.parse_quantity(request.data.get("quantity", 1))
        if quantity is None:
            return Response(
                {"detail": "La cantidad debe ser un número entre 1 y 99."},
                status=400,
            )

        with transaction.atomic():
            item, created = CartItem.objects.select_for_update().get_or_create(
                user=request.user,
                product=product,
                defaults={"quantity": quantity},
            )
            if not created:
                updated_quantity = item.quantity + quantity
                if updated_quantity > 99:
                    return Response(
                        {"detail": "No puedes agregar más de 99 unidades."},
                        status=400,
                    )
                item.quantity = updated_quantity
                item.save(update_fields=["quantity", "updated_at"])

        return Response(
            {"created": created, "item": CartItemSerializer(item).data},
            status=201 if created else 200,
        )

    def delete(self, request):
        deleted, _ = CartItem.objects.filter(user=request.user).delete()
        return Response({"deleted": deleted})


class CartItemDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, product_id):
        return self._update(request, product_id)

    def put(self, request, product_id):
        return self._update(request, product_id)

    def _update(self, request, product_id):
        item = (
            CartItem.objects.filter(user=request.user, product_id=product_id)
            .select_related("product", "product__store")
            .first()
        )
        if item is None:
            return Response(
                {"detail": "La oferta no está en tu carrito."}, status=404
            )

        quantity = CartView.parse_quantity(request.data.get("quantity"))
        if quantity is None:
            return Response(
                {"detail": "La cantidad debe ser un número entre 1 y 99."},
                status=400,
            )

        item.quantity = quantity
        item.save(update_fields=["quantity", "updated_at"])
        return Response({"item": CartItemSerializer(item).data})

    def delete(self, request, product_id):
        deleted, _ = CartItem.objects.filter(
            user=request.user, product_id=product_id
        ).delete()
        if not deleted:
            return Response(
                {"detail": "La oferta no está en tu carrito."}, status=404
            )
        return Response({"deleted": True})
