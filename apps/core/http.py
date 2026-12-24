"""Client HTTP commun aux fournisseurs de paiement."""

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def provider_session() -> requests.Session:
    """
    Session avec délais stricts et TLS vérifié (par défaut dans requests).
    Les nouvelles tentatives ne concernent que les GET : on ne rejoue jamais
    automatiquement une création de paiement.
    """
    session = requests.Session()
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = f"{settings.SITE_NAME}-payments/1.0"
    return session


def timeout() -> tuple[int, int]:
    return settings.PAYMENTS["HTTP_TIMEOUT"]
