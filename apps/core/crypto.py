"""
Chiffrement applicatif des données très sensibles (coordonnées de versement).
Fernet = AES-128-CBC + HMAC-SHA256, authentifié. MultiFernet permet la
rotation des clés : la première chiffre, toutes déchiffrent.
"""

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@lru_cache(maxsize=4)
def _fernet(keys: tuple[str, ...]) -> MultiFernet:
    if not keys:
        raise ImproperlyConfigured(
            "FIELD_ENCRYPTION_KEYS est vide. Générez une clé : python manage.py generate_encryption_key"
        )
    return MultiFernet([Fernet(k.encode()) for k in keys])


def _current() -> MultiFernet:
    return _fernet(tuple(settings.FIELD_ENCRYPTION_KEYS))


def encrypt_str(value: str) -> str:
    return _current().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_str(token: str) -> str:
    try:
        return _current().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Donnée chiffrée illisible (clé absente ou donnée altérée).") from exc


def generate_key() -> str:
    return Fernet.generate_key().decode("ascii")
