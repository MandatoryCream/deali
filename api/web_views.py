import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from api.cache import invalidate_catalog_cache
from api.customer_assets import customer_asset_paths
from api.forms import (
    AdminSetupForm,
    ProductAdminForm,
    RegistrationForm,
    SiteSettingForm,
    StaffAuthenticationForm,
)
from api.models import Product, ScrapeLog, SiteSetting, Store, User, Wishlist
from api.services import WorkflowDispatchError, dispatch_scrape_workflow

logger = logging.getLogger(__name__)
staff_required = user_passes_test(lambda user: user.is_staff, login_url="manage-login")


def home(request):
    if settings.DEALI_FRONTEND_URL:
        return redirect(settings.DEALI_FRONTEND_URL)
    return redirect("account-home")


class AccountLoginView(auth_views.LoginView):
    template_name = "api/account_login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        return resolve_url(settings.LOGIN_REDIRECT_URL)


def staff_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("manage-dashboard")
    return auth_views.LoginView.as_view(
        template_name="api/login.html",
        authentication_form=StaffAuthenticationForm,
        redirect_authenticated_user=False,
    )(request)


@never_cache
@require_http_methods(["GET", "POST"])
def admin_setup(request):
    if not settings.DEALI_ADMIN_SETUP_TOKEN:
        raise Http404

    if (
        SiteSetting.objects.filter(pk=1, admin_bootstrap_complete=True).exists()
        or User.objects.filter(is_superuser=True).exists()
    ):
        raise Http404

    form = AdminSetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not constant_time_compare(
            form.cleaned_data["setup_token"],
            settings.DEALI_ADMIN_SETUP_TOKEN,
        ):
            form.add_error("setup_token", "El token de configuración no es válido.")
            logger.warning("Initial administrator setup rejected; invalid token.")
        else:
            with transaction.atomic():
                SiteSetting.objects.get_or_create(pk=1)
                site_setting = SiteSetting.objects.select_for_update().get(pk=1)
                if (
                    site_setting.admin_bootstrap_complete
                    or User.objects.filter(is_superuser=True).exists()
                ):
                    raise Http404

                user, _ = User.objects.get_or_create(
                    email=form.cleaned_data["email"]
                )
                user.set_password(form.cleaned_data["password"])
                user.is_active = True
                user.is_staff = True
                user.is_superuser = True
                user.save(
                    update_fields=[
                        "password",
                        "is_active",
                        "is_staff",
                        "is_superuser",
                    ]
                )
                site_setting.admin_bootstrap_complete = True
                site_setting.save(update_fields=["admin_bootstrap_complete"])

            login(request, user)
            logger.info("Initial administrator account configured.")
            messages.success(
                request,
                "La cuenta administradora está lista. Ya puedes gestionar Deali.",
            )
            return redirect("manage-dashboard")

    return render(request, "api/admin_setup.html", {"form": form})


def account_register(request):
    if request.user.is_authenticated:
        return redirect("account-home")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = User.objects.create_user(
            email=form.cleaned_data["email"],
            password=form.cleaned_data["password"],
        )
        login(request, user)
        messages.success(request, "Tu cuenta está lista. ¡Bienvenido a Deali!")
        return redirect("account-home")
    return render(request, "api/account_register.html", {"form": form})


@login_required(login_url="account-login")
@never_cache
def account_home(request):
    if request.user.is_staff:
        return redirect("manage-dashboard")

    assets = customer_asset_paths()
    if assets is None:
        return render(request, "api/customer_app_unavailable.html", status=503)
    return render(request, "api/customer_app.html", assets)


@require_POST
def account_logout(request):
    logout(request)
    return redirect(settings.DEALI_FRONTEND_URL or "account-login")


@login_required(login_url="account-login")
@require_POST
def account_favorite(request, product_id):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    favorite, created = Wishlist.objects.get_or_create(
        user=request.user, product=product
    )
    if not created:
        favorite.delete()
        messages.success(request, "Quitamos la oferta de tus favoritos.")
    else:
        messages.success(request, "Guardamos la oferta en tus favoritos.")
    return redirect("account-home")


@login_required
@staff_required
def dashboard(request):
    since = timezone.now() - timedelta(hours=24)
    latest_logs = ScrapeLog.objects.select_related("store")[:8]
    blocked_logs = ScrapeLog.objects.select_related("store").filter(
        blocked=True, execution_date__gte=since
    )[:5]
    return render(
        request,
        "api/dashboard.html",
        {
            "product_count": Product.objects.filter(is_active=True).count(),
            "user_count": User.objects.filter(is_active=True).count(),
            "store_count": Store.objects.filter(is_active=True).count(),
            "latest_logs": latest_logs,
            "blocked_logs": blocked_logs,
            "has_blocked_logs": blocked_logs.exists(),
        },
    )


@login_required
@staff_required
def offer_list(request):
    offers = Product.objects.select_related("store").order_by("-last_updated")
    query = request.GET.get("q", "").strip()[:100]
    if query:
        offers = offers.filter(name__icontains=query)
    store = request.GET.get("store", "")
    if store in {"jumbo", "unimarc"}:
        offers = offers.filter(store__slug=store)
    return render(
        request,
        "api/offers.html",
        {"offers": offers[:100], "query": query, "selected_store": store},
    )


@login_required
@staff_required
def offer_edit(request, product_id):
    product = get_object_or_404(Product.objects.select_related("store"), id=product_id)
    form = ProductAdminForm(request.POST or None, instance=product)
    if request.method == "POST" and form.is_valid():
        form.save()
        invalidate_catalog_cache()
        messages.success(request, "La oferta se actualizó correctamente.")
        return redirect("manage-offers")
    return render(
        request,
        "api/offer_edit.html",
        {"form": form, "product": product},
    )


@login_required
@staff_required
def user_list(request):
    users = User.objects.order_by("-created_at")
    return render(
        request,
        "api/users.html",
        {"users": users[:100], "can_manage_roles": request.user.is_superuser},
    )


@login_required
@staff_required
@require_POST
def user_update(request, user_id):
    if not request.user.is_superuser:
        return HttpResponseForbidden("No tienes permiso para modificar roles.")
    user = get_object_or_404(User, id=user_id)
    if user.pk == request.user.pk or user.is_superuser:
        messages.error(request, "No puedes modificar esta cuenta desde este formulario.")
        return redirect("manage-users")
    action = request.POST.get("action")
    if action == "toggle-active":
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
    elif action == "toggle-admin":
        user.is_staff = not user.is_staff
        user.save(update_fields=["is_staff"])
    else:
        messages.error(request, "La acción solicitada no es válida.")
        return redirect("manage-users")
    logger.info("Account state updated by administrator; target_id=%s", user.pk)
    messages.success(request, "La cuenta se actualizó.")
    return redirect("manage-users")


@login_required
@staff_required
def settings_view(request):
    setting = SiteSetting.get_solo()
    form = SiteSettingForm(request.POST or None, instance=setting)
    if request.method == "POST" and form.is_valid():
        form.save()
        invalidate_catalog_cache()
        messages.success(request, "El umbral mínimo se actualizó.")
        return redirect("manage-settings")
    return render(request, "api/settings.html", {"form": form})


@login_required
@staff_required
def scrape_logs(request):
    logs = ScrapeLog.objects.select_related("store")[:100]
    return render(request, "api/scrapes.html", {"logs": logs})


@login_required
@staff_required
def scrape_alerts(request):
    since = timezone.now() - timedelta(hours=24)
    latest = (
        ScrapeLog.objects.select_related("store")
        .filter(blocked=True, execution_date__gte=since)
        .first()
    )
    if latest is None:
        return JsonResponse({"blocked": False})
    return JsonResponse(
        {
            "blocked": True,
            "store": latest.store.name,
            "execution_date": latest.execution_date.isoformat(),
            "detail": latest.error_trace[:240],
        }
    )


@login_required
@staff_required
@require_POST
def scrape_run(request):
    try:
        dispatch_scrape_workflow()
    except WorkflowDispatchError as exc:
        messages.error(request, str(exc))
        return redirect("manage-scrapes")
    logger.info("Manual scraper workflow dispatched by staff id=%s", request.user.pk)
    messages.success(
        request,
        "Se solicitó la ejecución. El estado aparecerá en las bitácoras cuando termine.",
    )
    return redirect("manage-scrapes")
