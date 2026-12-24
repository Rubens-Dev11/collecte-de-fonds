"""Réglages de test : rapides, isolés, sans réseau ni secret réel."""
import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key-" + "x" * 50)
os.environ.setdefault("DJANGO_DEBUG", "False")
os.environ.setdefault("SITE_URL", "https://collecte.test")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver,collecte.test")
os.environ.setdefault("DATABASE_URL", "sqlite://:memory:")
os.environ.setdefault("PAYMENTS_SANDBOX_ENABLED", "True")
# Clé Fernet de test uniquement.
os.environ.setdefault("FIELD_ENCRYPTION_KEYS", "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktMDAwMDA=")

from .settings import *  # noqa: E402,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SECURE_SSL_REDIRECT = False
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.StaticFilesStorage"  # noqa: F405
SILENCED_SYSTEM_CHECKS = ["collecte.E002"]  # bac à sable autorisé en test
# Indépendant du .env local : aucun compte de virement sauf si un test en configure.
PAYMENTS["BANK_TRANSFER"] = {"ACCOUNTS": [], "EXPIRY_DAYS": 21}  # noqa: F405
