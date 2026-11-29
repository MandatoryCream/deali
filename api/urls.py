from django.urls import path

from api import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("offers/", views.OfferListView.as_view(), name="offers"),
    path("stores/", views.StoreListView.as_view(), name="stores"),
    path("categories/", views.CategoryListView.as_view(), name="categories"),
    path("auth/csrf/", views.CsrfView.as_view(), name="csrf"),
    path("auth/register/", views.RegisterView.as_view(), name="register"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("wishlist/", views.WishlistListCreateView.as_view(), name="wishlist"),
    path(
        "wishlist/<uuid:product_id>/",
        views.WishlistDeleteView.as_view(),
        name="wishlist-delete",
    ),
    path("cart/", views.CartView.as_view(), name="cart"),
    path(
        "cart/<uuid:product_id>/",
        views.CartItemDetailView.as_view(),
        name="cart-item",
    ),
]
