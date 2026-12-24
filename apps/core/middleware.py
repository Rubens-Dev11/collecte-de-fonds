from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import patch_cache_control


class SecurityHeadersMiddleware:
    """En-têtes complémentaires à ceux de Django et de django-csp."""

    PERMISSIONS_POLICY = (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=(), "
        "magnetometer=(), gyroscope=(), accelerometer=(), interest-cohort=()"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Permissions-Policy", self.PERMISSIONS_POLICY)
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        # Pages d'un utilisateur connecté : jamais en cache (navigateur partagé, proxy).
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not request.path.startswith(settings.STATIC_URL):
            patch_cache_control(response, no_store=True, private=True)
        return response


class EnforceStaffMFAMiddleware:
    """
    Le personnel (staff) DOIT avoir activé la double authentification avant
    d'accéder à quoi que ce soit d'autre que la configuration de son compte.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.allowed_prefixes = ("/accounts/", settings.STATIC_URL, settings.MEDIA_URL)

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff:
            if not request.path.startswith(self.allowed_prefixes):
                from allauth.mfa.utils import is_mfa_enabled

                if not is_mfa_enabled(user):
                    messages.warning(
                        request,
                        "La double authentification est obligatoire pour les comptes d'administration.",
                    )
                    return redirect(reverse("mfa_activate_totp"))
        return self.get_response(request)
