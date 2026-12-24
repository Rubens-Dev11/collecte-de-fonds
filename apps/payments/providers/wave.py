"""
Wave Checkout API (https://docs.wave.com/checkout).

Disponible pour les comptes Wave Business (Sénégal, Côte d'Ivoire…, en XOF).
Au Cameroun, Wave opère via la CBC : l'accès à l'API marchande se négocie
directement avec Wave Business. En attendant, Wave XOF passe par CinetPay.
Webhooks signés : en-tête Wave-Signature « t=<ts>,v1=<hmac> »,
HMAC-SHA256(secret, ts + corps brut), fenêtre de rejeu de 5 minutes.
"""

import hashlib
import hmac
import json
import time

import requests
from django.conf import settings

from apps.core.http import provider_session, timeout
from apps.core.money import major_str, to_minor

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, ProviderError, VerifiedPayment, WebhookNotification

API = "https://api.wave.com/v1"
REPLAY_WINDOW = 300  # secondes


class WaveProvider(PaymentProvider):
    name = "wave"
    label = "Wave"

    @property
    def capabilities(self) -> dict[str, set[str]]:
        # Devise du compte Wave Business : XOF (Sénégal, Côte d'Ivoire…) ou XAF (Cameroun).
        return {"wave": set(self.config.get("CURRENCIES") or ["XOF"])}

    checkout_domains = ("wave.com",)

    def is_configured(self) -> bool:
        return bool(self.config.get("API_KEY"))

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.config['API_KEY']}", "Content-Type": "application/json"}

    def create_checkout(self, donation, urls) -> CheckoutSession:
        body = {
            "amount": major_str(donation.amount_minor, donation.currency),
            "currency": donation.currency,
            "success_url": urls.return_url,
            "error_url": urls.cancel_url,
            "client_reference": donation.reference,
        }
        try:
            resp = provider_session().post(f"{API}/checkout/sessions", headers=self._headers(), json=body, timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("Wave injoignable") from exc
        if resp.status_code >= 400 or not data.get("wave_launch_url"):
            raise ProviderError(f"Wave : {data.get('message', 'refus')}")
        return CheckoutSession(checkout_url=data["wave_launch_url"], provider_reference=data["id"])

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        if not donation.provider_reference:
            return VerifiedPayment(status="pending")
        try:
            resp = provider_session().get(
                f"{API}/checkout/sessions/{donation.provider_reference}", headers=self._headers(), timeout=timeout()
            )
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("Wave injoignable") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"Wave : erreur {resp.status_code}")
        if data.get("client_reference") != donation.reference:
            raise ProviderError("Wave : session sans rapport avec ce don")

        payment, checkout = data.get("payment_status"), data.get("checkout_status")
        if payment == "succeeded":
            status = "succeeded"
        elif payment == "cancelled":
            status = "cancelled"
        elif checkout == "expired":
            status = "expired"
        else:
            status = "pending"
        currency = data.get("currency")
        minor = to_minor(data["amount"], currency) if data.get("amount") and currency else None
        return VerifiedPayment(
            status=status,
            amount_minor=minor,
            currency=currency,
            provider_payment_id=data.get("transaction_id") or "",
            raw_status=f"{checkout}/{payment}",
        )

    def parse_webhook(self, request) -> WebhookNotification:
        secret = self.config.get("WEBHOOK_SECRET", "")
        if not secret:
            raise InvalidWebhook("WAVE_WEBHOOK_SECRET absent")
        verify_wave_signature(request.headers.get("Wave-Signature", ""), request.body, secret)
        try:
            event = json.loads(request.body)
        except ValueError as exc:
            raise InvalidWebhook("JSON invalide") from exc
        data = event.get("data") or {}
        return WebhookNotification(
            event_id=str(event.get("id", "")) or "sha256:" + hashlib.sha256(request.body).hexdigest(),
            reference=data.get("client_reference", ""),
            provider_reference=data.get("id", ""),
            payload={"type": event.get("type")},
        )


def verify_wave_signature(header: str, body: bytes, secret: str, now: float | None = None) -> None:
    parts = [p.split("=", 1) for p in header.split(",") if "=" in p]
    timestamp = next((v for k, v in parts if k.strip() == "t"), "")
    signatures = [v for k, v in parts if k.strip() == "v1"]
    if not timestamp.isdigit() or not signatures:
        raise InvalidWebhook("en-tête Wave-Signature mal formé")
    if abs((now or time.time()) - int(timestamp)) > REPLAY_WINDOW:
        raise InvalidWebhook("signature Wave expirée (rejeu ?)")
    expected = hmac.new(secret.encode(), timestamp.encode() + body, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s.strip()) for s in signatures):
        raise InvalidWebhook("signature Wave invalide")


def build(config=None) -> WaveProvider:
    return WaveProvider(config or settings.PAYMENTS["WAVE"])
