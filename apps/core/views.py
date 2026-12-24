from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

from .audit import log_event


def csrf_failure(request, reason=""):
    log_event("security.csrf_failure", request=request, level="warning", path=request.path[:200])
    return render(request, "core/csrf_failure.html", status=403)


def ratelimited(request, exception=None):
    return render(request, "core/ratelimited.html", status=429)


@require_GET
def security_page(request):
    from apps.payments.routing import method_available

    return render(request, "core/security.html", {"crypto_available": method_available("crypto")})


@require_GET
def privacy_page(request):
    return render(request, "core/privacy.html")


@require_GET
def terms_page(request):
    return render(request, "core/terms.html")


@require_GET
@cache_control(max_age=86400, public=True)
def robots_txt(request):
    lines = [
        "User-agent: *",
        f"Disallow: /{settings.ADMIN_URL}",
        "Disallow: /accounts/",
        "Disallow: /tableau-de-bord/",
        "Disallow: /dons/",
        "Disallow: /webhooks/",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@require_GET
@cache_control(max_age=86400, public=True)
def security_txt(request):
    contact = getattr(settings, "SECURITY_CONTACT", "") or settings.DEFAULT_FROM_EMAIL
    body = (
        f"Contact: mailto:{contact.split('<')[-1].rstrip('>')}\n"
        "Expires: 2027-12-31T23:59:59Z\n"
        "Preferred-Languages: fr, en\n"
        f"Canonical: {settings.SITE_URL}/.well-known/security.txt\n"
    )
    return HttpResponse(body, content_type="text/plain")


def favicon(request):
    # Calculé à la requête : le manifeste des fichiers statiques n'existe qu'après collectstatic.
    from django.shortcuts import redirect
    from django.templatetags.static import static

    return redirect(static("img/favicon.svg"), permanent=True)
