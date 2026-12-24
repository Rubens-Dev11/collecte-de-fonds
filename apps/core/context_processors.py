from django.conf import settings

from .turnstile import turnstile_enabled


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "ORGANIZATION_NAME": settings.ORGANIZATION_NAME,
        "ADMIN_URL": settings.ADMIN_URL,
        "SITE_URL": settings.SITE_URL,
        "TURNSTILE_SITE_KEY": settings.TURNSTILE_SITE_KEY if turnstile_enabled() else "",
        "SANDBOX_ENABLED": settings.PAYMENTS["SANDBOX_ENABLED"],
    }
