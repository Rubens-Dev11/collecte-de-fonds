"""
Configuration Django de la plateforme de collecte.

Principe : tout ce qui est sensible ou dépend de l'environnement vient des
variables d'environnement (fichier .env en local, secrets du serveur en
production). Les valeurs par défaut sont sûres : DEBUG désactivé, HTTPS
obligatoire, cookies sécurisés. Rien de secret n'est écrit dans le code.
"""

from pathlib import Path

import environ
from csp.constants import NONCE, NONE, SELF
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env", parse_comments=True)

# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------
DEBUG = env.bool("DJANGO_DEBUG", default=False)
SITE_NAME = env("SITE_NAME", default="Collecte")
# L'association qui collecte (une seule organisation reçoit les fonds).
ORGANIZATION_NAME = env("ORGANIZATION_NAME", default=SITE_NAME)
ORGANIZATION_COUNTRY = env("ORGANIZATION_COUNTRY", default="CM")
# Devise de référence de l'association : objectifs, totaux et convertisseur.
HOME_CURRENCY = env("HOME_CURRENCY", default="XAF")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key-ne-jamais-utiliser-en-production-0000000000"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY est obligatoire hors mode DEBUG.")

ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"] if DEBUG else []
)
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# URL publique canonique. Sert à construire les URL de retour et de webhook
# envoyées aux fournisseurs : on ne se fie JAMAIS à l'en-tête Host reçu.
SITE_URL = env("SITE_URL", default="http://127.0.0.1:8000" if DEBUG else "").rstrip("/")
if not SITE_URL:
    raise ImproperlyConfigured("SITE_URL est obligatoire (ex. https://collecte.example.org).")

# URL de l'administration, à personnaliser pour la soustraire aux robots.
ADMIN_URL = env("DJANGO_ADMIN_URL", default="gestion/").strip("/") + "/"

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "allauth",
    "allauth.account",
    "allauth.mfa",
    "csp",
    "apps.core",
    "apps.accounts",
    "apps.campaigns",
    "apps.payments",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "csp.middleware.CSPMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "apps.core.middleware.EnforceStaffMFAMiddleware",
    "django_ratelimit.middleware.RatelimitMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "csp.context_processors.nonce",
                "apps.core.context_processors.site",
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Base de données et cache
# ---------------------------------------------------------------------------
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"].setdefault("CONN_MAX_AGE", 60)

REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "dashboard"

# allauth : connexion par e-mail, e-mail vérifié obligatoire, anti-énumération.
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_SESSION_REMEMBER = False
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = True
ACCOUNT_LOGOUT_REDIRECT_URL = "home"
ACCOUNT_SIGNUP_FORM_HONEYPOT_FIELD = "site_web"
ACCOUNT_EMAIL_SUBJECT_PREFIX = f"[{SITE_NAME}] "
# Seule l'équipe de l'association a un compte : les donateurs n'en ont pas besoin.
# Inscriptions publiques fermées ; les comptes sont créés depuis l'administration.
ACCOUNT_ADAPTER = "apps.accounts.adapter.AccountAdapter"
ACCOUNT_ALLOW_SIGNUPS = env.bool("ACCOUNT_ALLOW_SIGNUPS", default=False)

# Double authentification : TOTP, codes de secours, clés de sécurité / passkeys.
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes", "webauthn"]
MFA_PASSKEY_LOGIN_ENABLED = True
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = DEBUG
MFA_TOTP_ISSUER = SITE_NAME

# ---------------------------------------------------------------------------
# Sessions, cookies et en-têtes de sécurité
# ---------------------------------------------------------------------------
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 h
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"  # Lax : nécessaire au retour depuis la page du fournisseur
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

if not DEBUG:
    SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
    SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = env.bool("DJANGO_HSTS_PRELOAD", default=False)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Préfixe __Host- : cookie lié à l'hôte exact, HTTPS obligatoire, pas de Domain.
    SESSION_COOKIE_NAME = "__Host-session"
    CSRF_COOKIE_NAME = "__Host-csrftoken"

# Derrière un proxy (Caddy, Nginx, load balancer) qui termine le TLS.
BEHIND_PROXY = env.bool("DJANGO_BEHIND_PROXY", default=False)
TRUSTED_PROXY_COUNT = env.int("DJANGO_TRUSTED_PROXY_COUNT", default=1 if BEHIND_PROXY else 0)
if BEHIND_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Content Security Policy : aucun script en ligne, aucune ressource tierce
# hormis le CAPTCHA Turnstile s'il est activé.
TURNSTILE_SITE_KEY = env("TURNSTILE_SITE_KEY", default="")
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="")
_turnstile = ["https://challenges.cloudflare.com"] if TURNSTILE_SITE_KEY else []
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": [SELF],
        "script-src": [SELF, NONCE, *_turnstile],
        "style-src": [SELF],
        "img-src": [SELF, "data:"],
        "font-src": [SELF],
        "connect-src": [SELF, *_turnstile],
        "frame-src": _turnstile or [NONE],
        "frame-ancestors": [NONE],
        "form-action": [SELF],
        "base-uri": [NONE],
        "object-src": [NONE],
        **({} if DEBUG else {"upgrade-insecure-requests": True}),
    },
}

# Limitation de débit (anti-bourrage de cartes, anti-force brute).
RATELIMIT_IP_META_KEY = "apps.core.net.client_ip"
RATELIMIT_VIEW = "apps.core.views.ratelimited"

# ---------------------------------------------------------------------------
# Fichiers
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 Mo
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_SIZE
FILE_UPLOAD_PERMISSIONS = 0o640

# ---------------------------------------------------------------------------
# Chiffrement applicatif (coordonnées de versement)
# ---------------------------------------------------------------------------
# Une ou plusieurs clés Fernet séparées par des virgules ; la première chiffre,
# toutes déchiffrent (rotation). Générer : python manage.py generate_encryption_key
FIELD_ENCRYPTION_KEYS = env.list("FIELD_ENCRYPTION_KEYS", default=[])

# ---------------------------------------------------------------------------
# E-mail
# ---------------------------------------------------------------------------
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default=f"{ORGANIZATION_NAME} <no-reply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "fr"
TIME_ZONE = env("TIME_ZONE", default="Africa/Douala")
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Paiements
# ---------------------------------------------------------------------------
PAYMENTS = {
    # Fournisseur fictif réservé à la suite de tests automatisés (config/test_settings.py).
    # Il n'est activable par aucune variable d'environnement : le site n'affiche que de vrais prestataires.
    "SANDBOX_ENABLED": False,
    # Commission de la plateforme en points de base (100 = 1 %).
    "PLATFORM_FEE_BPS": env.int("PLATFORM_FEE_BPS", default=0),
    "HTTP_TIMEOUT": (5, 20),
    # Règle des quatre yeux sur les retraits : la personne qui approuve un retrait
    # n'est ni celle qui l'a demandé, ni celle qui confirme le virement.
    # Ne la désactivez que tant qu'une seule personne gère l'association.
    "PAYOUT_FOUR_EYES": env.bool("PAYOUT_FOUR_EYES", default=True),
    # Ordre de préférence des fournisseurs pour chaque moyen de paiement.
    # Un fournisseur n'est utilisé que si ses clés sont configurées et qu'il
    # accepte la devise du don.
    "ROUTING": {
        "card": ["stripe", "flutterwave", "cinetpay"],
        "paypal": ["paypal"],
        "mobile_money": ["cinetpay", "flutterwave"],
        "wave": ["wave", "cinetpay"],
        "crypto": ["nowpayments", "btcpay"],
        "bank_transfer": ["bank_transfer"],
    },
    "STRIPE": {
        "SECRET_KEY": env("STRIPE_SECRET_KEY", default=""),
        "WEBHOOK_SECRET": env("STRIPE_WEBHOOK_SECRET", default=""),
    },
    "PAYPAL": {
        "CLIENT_ID": env("PAYPAL_CLIENT_ID", default=""),
        "CLIENT_SECRET": env("PAYPAL_CLIENT_SECRET", default=""),
        "WEBHOOK_ID": env("PAYPAL_WEBHOOK_ID", default=""),
        "MODE": env("PAYPAL_MODE", default="sandbox"),  # sandbox | live
    },
    "FLUTTERWAVE": {
        "SECRET_KEY": env("FLUTTERWAVE_SECRET_KEY", default=""),
        "WEBHOOK_HASH": env("FLUTTERWAVE_WEBHOOK_HASH", default=""),
    },
    "CINETPAY": {
        "API_KEY": env("CINETPAY_API_KEY", default=""),
        "SITE_ID": env("CINETPAY_SITE_ID", default=""),
        "SECRET_KEY": env("CINETPAY_SECRET_KEY", default=""),
        # À activer après validation sur une vraie notification (voir README).
        "VERIFY_HMAC": env.bool("CINETPAY_VERIFY_HMAC", default=False),
    },
    "WAVE": {
        "API_KEY": env("WAVE_API_KEY", default=""),
        "WEBHOOK_SECRET": env("WAVE_WEBHOOK_SECRET", default=""),
        # Devise(s) de votre compte Wave Business : XOF (Sénégal, Côte d'Ivoire…) ou XAF (Cameroun).
        "CURRENCIES": env.list("WAVE_CURRENCIES", default=["XOF", "XAF"]),
    },
    # Cryptomonnaies : le don reste libellé en USD, EUR… ; le donateur paie en crypto au cours du moment.
    "NOWPAYMENTS": {
        "API_KEY": env("NOWPAYMENTS_API_KEY", default=""),
        "IPN_SECRET": env("NOWPAYMENTS_IPN_SECRET", default=""),
        "API_URL": env("NOWPAYMENTS_API_URL", default="https://api.nowpayments.io/v1"),
        "CURRENCIES": env.list("NOWPAYMENTS_CURRENCIES", default=["USD", "EUR", "GBP", "CAD", "CHF"]),
    },
    # Virement bancaire : comptes de l'association par devise (JSON), confirmés à la main par l'équipe.
    "BANK_TRANSFER": {
        "ACCOUNTS": env.json("BANK_TRANSFER_ACCOUNTS", default=[]),
        "EXPIRY_DAYS": env.int("BANK_TRANSFER_EXPIRY_DAYS", default=21),
    },
    "BTCPAY": {
        "URL": env("BTCPAY_URL", default=""),  # ex. https://btcpay.mon-association.org
        "API_KEY": env("BTCPAY_API_KEY", default=""),
        "STORE_ID": env("BTCPAY_STORE_ID", default=""),
        "WEBHOOK_SECRET": env("BTCPAY_WEBHOOK_SECRET", default=""),
        "CURRENCIES": env.list("BTCPAY_CURRENCIES", default=["USD", "EUR", "GBP", "CAD", "CHF"]),
    },
}

# ---------------------------------------------------------------------------
# Taux de change (affichage et convertisseur uniquement, jamais la comptabilité)
# ---------------------------------------------------------------------------
EXCHANGE_RATES = {
    # Source sans clé, mise à jour quotidienne. Attribution affichée sur le convertisseur.
    "URL": env("EXCHANGE_RATES_URL", default="https://open.er-api.com/v6/latest/EUR"),
    "ATTRIBUTION": env("EXCHANGE_RATES_ATTRIBUTION", default="ExchangeRate-API"),
    "ATTRIBUTION_URL": env("EXCHANGE_RATES_ATTRIBUTION_URL", default="https://www.exchangerate-api.com"),
    # Variation maximale acceptée d'une mise à jour à l'autre (0,5 = 50 %).
    "MAX_CHANGE": env.float("EXCHANGE_RATES_MAX_CHANGE", default=0.5),
}

# ---------------------------------------------------------------------------
# Journalisation
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "apps": {"handlers": ["console"], "level": env("APP_LOG_LEVEL", default="INFO"), "propagate": False},
    },
}
