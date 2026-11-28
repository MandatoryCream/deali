from django.contrib.auth import views as auth_views
from django.urls import path

from api import web_views

urlpatterns = [
    path("", web_views.home, name="home"),
    path("cuenta/login/", auth_views.LoginView.as_view(
        template_name="api/account_login.html",
        redirect_authenticated_user=True,
    ), name="account-login"),
    path("cuenta/registro/", web_views.account_register, name="account-register"),
    path("cuenta/", web_views.account_home, name="account-home"),
    path("cuenta/favoritos/<uuid:product_id>/", web_views.account_favorite, name="account-favorite"),
    path("cuenta/salir/", auth_views.LogoutView.as_view(), name="account-logout"),
    path("manage/setup/", web_views.admin_setup, name="manage-admin-setup"),
    path("manage/login/", web_views.staff_login, name="manage-login"),
    path("manage/logout/", auth_views.LogoutView.as_view(), name="manage-logout"),
    path("manage/", web_views.dashboard, name="manage-dashboard"),
    path("manage/offers/", web_views.offer_list, name="manage-offers"),
    path("manage/offers/<uuid:product_id>/", web_views.offer_edit, name="manage-offer-edit"),
    path("manage/users/", web_views.user_list, name="manage-users"),
    path("manage/users/<uuid:user_id>/", web_views.user_update, name="manage-user-update"),
    path("manage/settings/", web_views.settings_view, name="manage-settings"),
    path("manage/scrapes/", web_views.scrape_logs, name="manage-scrapes"),
    path("manage/scrapes/alerts/", web_views.scrape_alerts, name="manage-scrape-alerts"),
    path("manage/scrapes/run/", web_views.scrape_run, name="manage-scrape-run"),
]
