"""Détermination fiable de l'adresse IP du client."""

import ipaddress

from django.conf import settings


def client_ip(request) -> str:
    """
    Renvoie l'IP du client.

    Sans proxy, REMOTE_ADDR fait foi. Derrière N proxys de confiance, on lit
    X-Forwarded-For en partant de la DROITE : les entrées de gauche peuvent
    être forgées par le client, seule celle ajoutée par notre proxy est fiable.
    """
    remote = request.META.get("REMOTE_ADDR", "")
    count = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if count > 0:
        forwarded = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(forwarded) >= count:
            candidate = forwarded[-count]
            if _valid(candidate):
                return candidate
    return remote if _valid(remote) else ""


def _valid(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True
