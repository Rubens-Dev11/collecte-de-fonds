"""
Virement bancaire — sans intermédiaire de paiement.

Le donateur reçoit les coordonnées du compte de l'association dans la devise
choisie et une référence unique à recopier dans le motif du virement. Le don
reste « en attente » jusqu'à ce que l'équipe constate l'arrivée des fonds sur le
relevé bancaire et confirme la réception (montant reçu + référence bancaire),
depuis l'espace association. Cette confirmation est tracée dans le journal
d'audit et passe l'écriture au grand livre.

Comptes configurés par devise dans BANK_TRANSFER_ACCOUNTS (JSON), par exemple :
un compte en francs CFA au Cameroun et un compte en euros pour la diaspora.
"""

from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, VerifiedPayment

ACCOUNT_FIELDS = (
    ("holder", "Titulaire"),
    ("bank", "Banque"),
    ("iban", "IBAN"),
    ("bic", "BIC / SWIFT"),
    ("account_number", "Numéro de compte"),
    ("routing_number", "Routing / transit"),
    ("bank_code", "Code banque"),
    ("branch_code", "Code guichet"),
    ("rib_key", "Clé RIB"),
    ("address", "Adresse de la banque"),
)


class BankTransferProvider(PaymentProvider):
    name = "bank_transfer"
    label = "Virement bancaire"

    @property
    def accounts(self) -> list[dict]:
        return [a for a in (self.config.get("ACCOUNTS") or []) if isinstance(a, dict) and a.get("currency")]

    @property
    def capabilities(self) -> dict[str, set[str]]:
        return {"bank_transfer": {a["currency"].upper() for a in self.accounts}}

    @property
    def checkout_domains(self):
        return (urlsplit(settings.SITE_URL).hostname or "localhost",)

    def is_configured(self) -> bool:
        return bool(self.accounts)

    def account_for(self, currency: str) -> dict | None:
        return next((a for a in self.accounts if a["currency"].upper() == (currency or "").upper()), None)

    def account_lines(self, currency: str) -> list[tuple[str, str]]:
        account = self.account_for(currency) or {}
        return [(label, str(account[key])) for key, label in ACCOUNT_FIELDS if account.get(key)]

    def create_checkout(self, donation, urls) -> CheckoutSession:
        url = settings.SITE_URL + reverse("bank_transfer_instructions", args=[donation.pk])
        return CheckoutSession(checkout_url=url, provider_reference=donation.reference)

    def expiry_days(self) -> int:
        return int(self.config.get("EXPIRY_DAYS") or 21)

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        # Aucune API à interroger : seule l'équipe confirme, sur relevé bancaire.
        if donation.created_at and timezone.now() - donation.created_at > timedelta(days=self.expiry_days()):
            return VerifiedPayment(status="expired", raw_status="no_transfer_received")
        return VerifiedPayment(status="pending", raw_status="awaiting_transfer")

    def parse_webhook(self, request):
        raise InvalidWebhook("le virement bancaire n'envoie pas de notification")


def build(config=None) -> BankTransferProvider:
    return BankTransferProvider(config or settings.PAYMENTS["BANK_TRANSFER"])
