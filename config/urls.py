from django.conf import settings
from django.contrib import admin
from django.contrib.auth.views import redirect_to_login
from django.urls import include, path, reverse
from django.views.static import serve

from apps.core import views as core_views


def admin_login(request, extra_context=None):
    """La connexion à l'admin passe obligatoirement par allauth (et donc par la double authentification)."""
    return redirect_to_login(request.GET.get("next", reverse("admin:index")), login_url=reverse("account_login"))


admin.site.login = admin_login
admin.site.site_header = f"{settings.SITE_NAME} — administration"
admin.site.site_title = settings.SITE_NAME
admin.site.index_title = "Pilotage"

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("compte/", include("apps.accounts.urls")),
    path("", include("apps.payments.urls")),
    path("", include("apps.campaigns.urls")),
    path("securite/", core_views.security_page, name="security"),
    path("comment-donner/", core_views.how_to_give, name="how_to_give"),
    path("confidentialite/", core_views.privacy_page, name="privacy"),
    path("conditions/", core_views.terms_page, name="terms"),
    path("robots.txt", core_views.robots_txt),
    path("favicon.ico", core_views.favicon),
    path(".well-known/security.txt", core_views.security_txt),
]

if settings.DEBUG:
    # En production, /media/ est servi par le proxy (voir deploy/Caddyfile).
    urlpatterns += [path("media/<path:path>", serve, {"document_root": settings.MEDIA_ROOT})]
