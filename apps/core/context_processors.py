from django.conf import settings

from apps.payments.providers import providers_in_test_mode

from .turnstile import turnstile_enabled

FOOTER_LOGOS = (
    ("visa", "Visa"), ("mastercard", "Mastercard"), ("paypal", "PayPal"), ("applepay", "Apple Pay"),
    ("googlepay", "Google Pay"), ("orange-money", "Orange Money"), ("mtn-momo", "MTN Mobile Money"),
    ("wave", "Wave"), ("bank", "Virement bancaire"),
)


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "ORGANIZATION_NAME": settings.ORGANIZATION_NAME,
        "ADMIN_URL": settings.ADMIN_URL,
        "SITE_URL": settings.SITE_URL,
        "TURNSTILE_SITE_KEY": settings.TURNSTILE_SITE_KEY if turnstile_enabled() else "",
        "PROVIDER_TEST_MODE": providers_in_test_mode(),
        "FOOTER_LOGOS": FOOTER_LOGOS,
    }
