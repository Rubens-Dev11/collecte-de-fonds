"""
Interface commune des fournisseurs de paiement.

Règle de sécurité centrale : un webhook ou un retour navigateur ne fait
JAMAIS foi. Il sert seulement de déclencheur. Le statut d'un paiement est
toujours relu côté serveur auprès de l'API du fournisseur (fetch_status),
avec notre clé secrète, puis comparé au montant et à la devise attendus.
Un attaquant qui forge une notification n'obtient donc rien.
"""

import hmac
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings


class ProviderError(Exception):
    """Erreur côté fournisseur (réseau, refus, réponse inattendue)."""


class InvalidWebhook(Exception):
    """Notification non authentifiée ou mal formée."""


@dataclass
class CheckoutSession:
    checkout_url: str
    provider_reference: str = ""


@dataclass
class VerifiedPayment:
    """Statut relu côté serveur. status : valeurs de Donation.Status."""

    status: str
    amount_minor: int | None = None
    currency: str | None = None
    provider_payment_id: str = ""
    raw_status: str = ""
    # Anomalie à signaler à l'équipe sans bloquer le statut (ex. paiement crypto partiel).
    review_reason: str = ""


@dataclass
class WebhookNotification:
    event_id: str
    reference: str = ""  # notre référence (Donation.reference)
    provider_reference: str = ""  # référence de session côté fournisseur
    provider_payment_id: str = ""
    hints: dict = field(default_factory=dict)
    payload: dict = field(default_factory=dict)


@dataclass
class CheckoutUrls:
    return_url: str
    cancel_url: str
    notify_url: str


class PaymentProvider(ABC):
    name: str = ""
    label: str = ""
    # moyen de paiement -> devises acceptées
    capabilities: dict[str, set[str]] = {}
    # domaines autorisés pour la redirection vers la page de paiement
    checkout_domains: tuple[str, ...] = ()

    def __init__(self, config: dict | None = None):
        self.config = config or {}

    # --- configuration -------------------------------------------------------
    @abstractmethod
    def is_configured(self) -> bool: ...

    def supports(self, method: str, currency: str) -> bool:
        return currency in self.capabilities.get(method, set())

    def supports_amount(self, currency: str, amount_minor: int) -> bool:
        """Plafond propre au fournisseur (en plus des limites générales par devise)."""
        return True

    def is_allowed_checkout_url(self, url: str) -> bool:
        """Empêche toute redirection ouverte : https + domaine du fournisseur uniquement."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" and not (settings.DEBUG and parts.scheme == "http"):
            return False
        return any(host == d or host.endswith("." + d) for d in self.checkout_domains)

    # --- cycle de paiement --------------------------------------------------
    @abstractmethod
    def create_checkout(self, donation, urls: CheckoutUrls) -> CheckoutSession: ...

    @abstractmethod
    def fetch_status(self, donation, hints: dict | None = None) -> VerifiedPayment: ...

    @abstractmethod
    def parse_webhook(self, request) -> WebhookNotification: ...

    def return_hints(self, query: dict) -> dict:
        """Indices transmis dans l'URL de retour (jamais utilisés sans vérification serveur)."""
        return {}


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode(), (b or "").encode())


def split_name(full: str) -> tuple[str, str]:
    parts = (full or "").strip().split()
    if not parts:
        return "Donateur", "Anonyme"
    if len(parts) == 1:
        return parts[0], parts[0]
    return " ".join(parts[:-1]), parts[-1]
