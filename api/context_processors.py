from django.conf import settings


def public_frontend(request):
    return {"frontend_url": settings.DEALI_FRONTEND_URL}
