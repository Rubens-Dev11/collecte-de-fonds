"""
Fournisseur fictif pour le développement et les démonstrations.

Il imite une page de paiement hébergée et permet de simuler un succès, un
échec, une annulation, ou un montant falsifié (pour vérifier que la
plateforme détecte l'incohérence). Interdit hors DEBUG (contrôle système).
"""

from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.urls import reverse

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, VerifiedPayment



def _state_key(reference: str) -> str:
    return f"sandbox:payment:{reference}"


def set_outcome(reference: str, outcome: str) -> None:
    cache.set(_state_key(reference), outcome, 60 * 60 * 24)


class SandboxProvider(PaymentProvider):
    name = "sandbox"
    label = "Bac à sable"

    @property
    def capabilities(self) -> dict[str, set[str]]:
        """Mêmes possibilités que l'ensemble des vrais fournisseurs, pour rester réaliste."""
        from .cinetpay import CinetPayProvider
        from .flutterwave import FlutterwaveProvider
        from .paypal import PayPalProvider
        from .stripe_provider import StripeProvider

        caps: dict[str, set[str]] = {}
        for cls in (StripeProvider, PayPalProvider, FlutterwaveProvider, CinetPayProvider):
            for method, currencies in cls.capabilities.items():
                caps.setdefault(method, set()).update(currencies)
        caps.setdefault("wave", set()).update(settings.PAYMENTS.get("WAVE", {}).get("CURRENCIES") or ["XOF"])
        for conf in ("NOWPAYMENTS", "BTCPAY"):
            caps.setdefault("crypto", set()).update(settings.PAYMENTS.get(conf, {}).get("CURRENCIES") or ["USD", "EUR"])
        return caps

    @property
    def checkout_domains(self):
        return (urlsplit(settings.SITE_URL).hostname or "localhost",)

    def is_configured(self) -> bool:
        return bool(settings.PAYMENTS["SANDBOX_ENABLED"])

    def create_checkout(self, donation, urls) -> CheckoutSession:
        url = settings.SITE_URL + reverse("sandbox_checkout", args=[donation.reference])
        return CheckoutSession(checkout_url=url, provider_reference=f"sbx_{donation.reference}")

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        outcome = cache.get(_state_key(donation.reference), "pending")
        if outcome == "succeeded":
            return VerifiedPayment("succeeded", donation.amount_minor, donation.currency, f"sbxpay_{donation.reference}", outcome)
        if outcome == "tampered":
            # Le « fournisseur » confirme un montant inférieur : doit être bloqué.
            return VerifiedPayment("succeeded", max(1, donation.amount_minor // 10), donation.currency, "", outcome)
        if outcome in ("failed", "cancelled"):
            return VerifiedPayment(outcome, raw_status=outcome)
        return VerifiedPayment("pending", raw_status=outcome)

    def parse_webhook(self, request):
        raise InvalidWebhook("le bac à sable n'envoie pas de webhook")
