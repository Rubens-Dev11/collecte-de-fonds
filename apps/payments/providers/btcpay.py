"""
BTCPay Server — dons en Bitcoin (et Lightning) sans intermédiaire.

Documentation : https://docs.btcpayserver.org/API/Greenfield/v1/

Logiciel libre que l'association héberge elle-même (ou chez un hébergeur BTCPay) :
aucun prestataire ne détient les fonds, ils arrivent directement dans le portefeuille
de l'association, sans commission.

Parcours : facture libellée dans la devise du don (USD, EUR…), BTCPay calcule le
montant en bitcoin avec la source de taux de la boutique.

Sécurité :
- Webhook signé : en-tête BTCPay-Sig = « sha256=<HMAC-SHA256(secret, corps brut)> ».
  Il ne sert que de déclencheur.
- Le statut est relu avec la clé d'API (GET /api/v1/invoices/{id}) ; la facture doit
  appartenir à notre boutique, porter notre référence (metadata.orderId) et le prix exact.
- Paiement partiel, en retard, en trop ou marqué payé à la main : signalé à l'équipe.

Clé d'API : permissions btcpay.store.cancreateinvoice et btcpay.store.canviewinvoices,
limitées à la boutique de l'association.
"""

import hashlib
import hmac
import json
from urllib.parse import quote, urlsplit

import requests
from django.conf import settings

from apps.core.http import provider_session, timeout
from apps.core.money import MoneyError, major_str, to_minor

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, ProviderError, VerifiedPayment, WebhookNotification

STATUS_MAP = {
    "New": "pending",
    "Processing": "pending",  # payé, en attente de confirmations
    "Settled": "succeeded",
    "Expired": "expired",
    "Invalid": "failed",
}

REVIEW_REASONS = {
    ("Settled", "Marked"): "Facture BTCPay marquée payée à la main : vérifier la réception des fonds.",
    ("Settled", "PaidOver"): "Paiement BTCPay supérieur au montant du don (trop-perçu).",
    ("Expired", "PaidPartial"): "Paiement BTCPay partiel avant expiration : rembourser ou contacter le donateur.",
    ("Expired", "PaidLate"): "Paiement BTCPay reçu après expiration : à valider dans BTCPay.",
}


class BTCPayProvider(PaymentProvider):
    name = "btcpay"
    label = "BTCPay Server"

    @property
    def capabilities(self) -> dict[str, set[str]]:
        # Devises pour lesquelles la source de taux de la boutique fournit un cours.
        return {"crypto": set(self.config.get("CURRENCIES") or ["USD", "EUR"])}

    @property
    def base_url(self) -> str:
        return (self.config.get("URL") or "").rstrip("/")

    @property
    def checkout_domains(self):
        host = (urlsplit(self.base_url).hostname or "").lower()
        return (host,) if host else ()

    def is_configured(self) -> bool:
        return bool(self.base_url and self.config.get("API_KEY") and self.config.get("STORE_ID"))

    def _headers(self) -> dict:
        return {"Authorization": f"token {self.config['API_KEY']}", "Content-Type": "application/json"}

    def create_checkout(self, donation, urls) -> CheckoutSession:
        store = quote(self.config["STORE_ID"], safe="")
        body = {
            "amount": major_str(donation.amount_minor, donation.currency),
            "currency": donation.currency,
            "metadata": {"orderId": donation.reference, "itemDesc": f"Don — {donation.campaign.title}"[:100]},
            "checkout": {"redirectURL": urls.return_url, "redirectAutomatically": True},
        }
        try:
            resp = provider_session().post(
                f"{self.base_url}/api/v1/stores/{store}/invoices", headers=self._headers(), json=body, timeout=timeout()
            )
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("BTCPay injoignable") from exc
        if resp.status_code >= 400 or not data.get("checkoutLink") or not data.get("id"):
            raise ProviderError(f"BTCPay : {data.get('message', 'refus') if isinstance(data, dict) else 'refus'}")
        if (data.get("metadata") or {}).get("orderId", donation.reference) != donation.reference:
            raise ProviderError("BTCPay : facture sans rapport avec ce don")
        return CheckoutSession(checkout_url=data["checkoutLink"], provider_reference=str(data["id"]))

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        if not donation.provider_reference:
            return VerifiedPayment(status="pending")
        invoice = quote(donation.provider_reference, safe="")
        try:
            resp = provider_session().get(f"{self.base_url}/api/v1/invoices/{invoice}", headers=self._headers(), timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("BTCPay injoignable") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"BTCPay : erreur {resp.status_code}")
        if data.get("storeId") != self.config["STORE_ID"]:
            raise ProviderError("BTCPay : facture d'une autre boutique")
        if (data.get("metadata") or {}).get("orderId") != donation.reference:
            raise ProviderError("BTCPay : facture sans rapport avec ce don")

        raw, extra = str(data.get("status") or ""), str(data.get("additionalStatus") or "None")
        currency = str(data.get("currency") or "").upper() or None
        try:
            minor = to_minor(data["amount"], currency) if currency and data.get("amount") not in (None, "") else None
        except (MoneyError, KeyError):
            minor = None
        return VerifiedPayment(
            status=STATUS_MAP.get(raw, "pending"),
            amount_minor=minor,
            currency=currency,
            provider_payment_id=str(data.get("id") or ""),
            raw_status=f"{raw}/{extra}",
            review_reason=REVIEW_REASONS.get((raw, extra), ""),
        )

    def parse_webhook(self, request) -> WebhookNotification:
        secret = self.config.get("WEBHOOK_SECRET", "")
        if not secret:
            raise InvalidWebhook("BTCPAY_WEBHOOK_SECRET absent")
        verify_btcpay_signature(request.headers.get("BTCPay-Sig", ""), request.body, secret)
        try:
            event = json.loads(request.body)
        except ValueError as exc:
            raise InvalidWebhook("JSON invalide") from exc
        if not isinstance(event, dict):
            raise InvalidWebhook("notification mal formée")
        if event.get("storeId") and event["storeId"] != self.config.get("STORE_ID"):
            raise InvalidWebhook("notification d'une autre boutique")
        return WebhookNotification(
            event_id=str(event.get("deliveryId") or "") or "sha256:" + hashlib.sha256(request.body).hexdigest(),
            reference=str((event.get("metadata") or {}).get("orderId") or ""),
            provider_reference=str(event.get("invoiceId") or ""),
            payload={"type": event.get("type")},
        )


def verify_btcpay_signature(header: str, body: bytes, secret: str) -> None:
    algo, _, signature = (header or "").partition("=")
    if algo.strip().lower() != "sha256" or not signature:
        raise InvalidWebhook("en-tête BTCPay-Sig mal formé")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise InvalidWebhook("signature BTCPay invalide")


def build(config=None) -> BTCPayProvider:
    return BTCPayProvider(config or settings.PAYMENTS["BTCPAY"])
