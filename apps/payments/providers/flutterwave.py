"""
Flutterwave Standard (page hébergée), API v3.

Cartes, Mobile Money francophone (MTN, Orange… en XAF/XOF), Mobile Money
Ghana, M-Pesa (KES), etc. Vérification : GET /v3/transactions/{id}/verify.
"""

import json
from decimal import Decimal

import requests
from django.conf import settings

from apps.core.http import provider_session, timeout
from apps.core.money import from_minor, to_minor

from .base import (
    CheckoutSession,
    InvalidWebhook,
    PaymentProvider,
    ProviderError,
    VerifiedPayment,
    WebhookNotification,
    constant_time_equals,
)

API = "https://api.flutterwave.com/v3"

MOBILE_MONEY_OPTION = {
    "XAF": "mobilemoneyfranco",
    "XOF": "mobilemoneyfranco",
    "GHS": "mobilemoneyghana",
    "KES": "mpesa",
    "UGX": "mobilemoneyuganda",
    "RWF": "mobilemoneyrwanda",
    "TZS": "mobilemoneytanzania",
    "ZMW": "mobilemoneyzambia",
}


class FlutterwaveProvider(PaymentProvider):
    name = "flutterwave"
    label = "Flutterwave"
    capabilities = {
        "card": {"USD", "EUR", "GBP", "NGN", "GHS", "KES", "ZAR", "XAF", "XOF", "UGX", "TZS", "RWF", "ZMW"},
        "mobile_money": set(MOBILE_MONEY_OPTION),
    }
    checkout_domains = ("flutterwave.com",)

    def is_configured(self) -> bool:
        return bool(self.config.get("SECRET_KEY"))

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.config['SECRET_KEY']}", "Content-Type": "application/json"}

    def create_checkout(self, donation, urls) -> CheckoutSession:
        option = "card" if donation.method == "card" else MOBILE_MONEY_OPTION[donation.currency]
        amount = from_minor(donation.amount_minor, donation.currency)
        body = {
            "tx_ref": donation.reference,
            "amount": str(amount),
            "currency": donation.currency,
            "redirect_url": urls.return_url,
            "payment_options": option,
            "customer": {"email": donation.donor_email, "name": donation.donor_name or "Donateur"},
            "customizations": {"title": settings.ORGANIZATION_NAME[:100], "description": f"Don — {donation.campaign.title}"[:100]},
            "meta": {"donation_reference": donation.reference},
        }
        try:
            resp = provider_session().post(f"{API}/payments", headers=self._headers(), json=body, timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("Flutterwave injoignable") from exc
        link = (data.get("data") or {}).get("link")
        if data.get("status") != "success" or not link:
            raise ProviderError(f"Flutterwave : {data.get('message', 'refus')}")
        return CheckoutSession(checkout_url=link, provider_reference=donation.reference)

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        hints = hints or {}
        tx_id = donation.provider_payment_id or str(hints.get("transaction_id") or "")
        if tx_id and not tx_id.isdigit():
            tx_id = ""
        url = (
            f"{API}/transactions/{tx_id}/verify"
            if tx_id
            else f"{API}/transactions/verify_by_reference?tx_ref={donation.reference}"
        )
        try:
            resp = provider_session().get(url, headers=self._headers(), timeout=timeout())
            payload = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("Flutterwave injoignable") from exc

        data = payload.get("data") or {}
        if payload.get("status") != "success" or not data:
            return VerifiedPayment(status="pending", raw_status=str(payload.get("message", ""))[:64])
        # Indispensable : l'identifiant de transaction peut venir de l'URL de retour,
        # donc on exige que la transaction corresponde bien à NOTRE référence.
        if data.get("tx_ref") != donation.reference:
            raise ProviderError("Flutterwave : transaction sans rapport avec ce don")

        raw = str(data.get("status", "")).lower()
        status = {"successful": "succeeded", "failed": "failed", "cancelled": "cancelled"}.get(raw, "pending")
        currency = data.get("currency")
        minor = to_minor(Decimal(str(data["amount"])), currency) if data.get("amount") is not None and currency else None
        return VerifiedPayment(
            status=status, amount_minor=minor, currency=currency, provider_payment_id=str(data.get("id", "")), raw_status=raw
        )

    def return_hints(self, query: dict) -> dict:
        tx = str(query.get("transaction_id", ""))[:20]
        return {"transaction_id": tx} if tx.isdigit() else {}

    def parse_webhook(self, request) -> WebhookNotification:
        expected = self.config.get("WEBHOOK_HASH")
        if not expected:
            raise InvalidWebhook("FLUTTERWAVE_WEBHOOK_HASH absent")
        if not constant_time_equals(request.headers.get("verif-hash", ""), expected):
            raise InvalidWebhook("verif-hash Flutterwave invalide")
        try:
            event = json.loads(request.body)
        except ValueError as exc:
            raise InvalidWebhook("JSON invalide") from exc
        data = event.get("data") or {}
        tx_id = str(data.get("id", ""))
        return WebhookNotification(
            event_id=f"{event.get('event', '')}:{tx_id}:{data.get('status', '')}",
            reference=str(data.get("tx_ref", "")),
            hints={"transaction_id": tx_id} if tx_id.isdigit() else {},
            payload={"event": event.get("event")},
        )


def build(config=None) -> FlutterwaveProvider:
    return FlutterwaveProvider(config or settings.PAYMENTS["FLUTTERWAVE"])
