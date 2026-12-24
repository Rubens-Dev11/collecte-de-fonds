"""Vérification serveur du CAPTCHA Cloudflare Turnstile (optionnel)."""

import logging

import requests
from django.conf import settings

logger = logging.getLogger("apps.security")
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def turnstile_enabled() -> bool:
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def verify_turnstile(token: str, ip: str = "") -> bool:
    if not turnstile_enabled():
        return True
    if not token:
        return False
    try:
        resp = requests.post(
            VERIFY_URL,
            data={"secret": settings.TURNSTILE_SECRET_KEY, "response": token, "remoteip": ip},
            timeout=(3, 8),
        )
        ok = bool(resp.json().get("success"))
    except (requests.RequestException, ValueError):
        logger.warning("turnstile verification unavailable")
        return False  # en cas de doute, on refuse
    return ok
