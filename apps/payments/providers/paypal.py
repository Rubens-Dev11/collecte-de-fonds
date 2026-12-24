"""
PayPal Orders v2 (HTTPS direct, sans SDK).

Le donateur approuve la commande sur paypal.com, puis la capture est faite
côté serveur lors de la vérification. PayPal n'accepte pas XAF/XOF : pour
un projet en francs CFA, le donateur paie en USD, CAD, EUR, GBP, CHF…
"""

import base64
import json
import time
from decimal import Decimal

import requests
from django.conf import settings
from django.core.cache import cache

from apps.core.http import provider_session, timeout
from apps.core.money import major_str, to_minor

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, ProviderError, VerifiedPayment, WebhookNotification

# Devises PayPal parmi celles de l'application. PayPal n'accepte pas le franc CFA.
PAYPAL_CURRENCIES = {
    "USD", "CAD", "MXN", "EUR", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK",
    "AUD", "NZD", "JPY", "HKD", "SGD", "ILS",
}
HOSTS = {"sandbox": "https://api-m.sandbox.paypal.com", "live": "https://api-m.paypal.com"}


class PayPalProvider(PaymentProvider):
    name = "paypal"
    label = "PayPal"
    capabilities = {"paypal": PAYPAL_CURRENCIES}
    checkout_domains = ("paypal.com",)

    def is_configured(self) -> bool:
        return bool(self.config.get("CLIENT_ID") and self.config.get("CLIENT_SECRET"))

    @property
    def base_url(self) -> str:
        return HOSTS["live" if self.config.get("MODE") == "live" else "sandbox"]

    # --- authentification ----------------------------------------------------
    def _token(self) -> str:
        cache_key = f"paypal:token:{self.config.get('MODE')}:{self.config['CLIENT_ID'][:12]}"
        token = cache.get(cache_key)
        if token:
            return token
        creds = base64.b64encode(f"{self.config['CLIENT_ID']}:{self.config['CLIENT_SECRET']}".encode()).decode()
        try:
            resp = provider_session().post(
                f"{self.base_url}/v1/oauth2/token",
                headers={"Authorization": f"Basic {creds}", "Content-Type": "application/x-www-form-urlencoded"},
                data={"grant_type": "client_credentials"},
                timeout=timeout(),
            )
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("PayPal : authentification impossible") from exc
        token = data["access_token"]
        cache.set(cache_key, token, max(60, int(data.get("expires_in", 3600)) - 300))
        return token

    def _request(self, method: str, path: str, *, body=None, request_id: str | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json"}
        if request_id:
            headers["PayPal-Request-Id"] = request_id  # idempotence
        try:
            resp = provider_session().request(
                method, f"{self.base_url}{path}", headers=headers, json=body, timeout=timeout()
            )
        except requests.RequestException as exc:
            raise ProviderError("PayPal injoignable") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"PayPal : erreur {resp.status_code}")
        return resp.json() if resp.content else {}

    # --- paiement --------------------------------------------------------------
    def create_checkout(self, donation, urls) -> CheckoutSession:
        body = {
            "intent": "CAPTURE",
            "purchase_units": [
                {
                    "reference_id": donation.reference,
                    "custom_id": donation.reference,
                    "invoice_id": donation.reference,
                    "description": f"Don — {donation.campaign.title}"[:127],
                    "amount": {"currency_code": donation.currency, "value": major_str(donation.amount_minor, donation.currency)},
                }
            ],
            "payment_source": {
                "paypal": {
                    "experience_context": {
                        "brand_name": settings.ORGANIZATION_NAME[:127],
                        "shipping_preference": "NO_SHIPPING",
                        "user_action": "PAY_NOW",
                        "return_url": urls.return_url,
                        "cancel_url": urls.cancel_url,
                    }
                }
            },
        }
        data = self._request("POST", "/v2/checkout/orders", body=body, request_id=f"order-{donation.reference}")
        link = next((l["href"] for l in data.get("links", []) if l.get("rel") in ("payer-action", "approve")), None)
        if not link or not data.get("id"):
            raise ProviderError("PayPal : réponse inattendue")
        return CheckoutSession(checkout_url=link, provider_reference=data["id"])

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        order_id = donation.provider_reference
        if not order_id:
            return VerifiedPayment(status="pending")
        order = self._request("GET", f"/v2/checkout/orders/{order_id}")
        unit = (order.get("purchase_units") or [{}])[0]
        ref = unit.get("reference_id") or unit.get("custom_id")
        if ref and ref != donation.reference:
            raise ProviderError("PayPal : commande sans rapport avec ce don")

        status = order.get("status")
        if status == "APPROVED":
            # Le donateur a validé : on capture (idempotent grâce à PayPal-Request-Id).
            order = self._request(
                "POST", f"/v2/checkout/orders/{order_id}/capture", body={}, request_id=f"capture-{donation.reference}"
            )
            status = order.get("status")
        if status == "VOIDED":
            return VerifiedPayment(status="cancelled", raw_status=status)
        if status != "COMPLETED":
            return VerifiedPayment(status="pending", raw_status=status or "")

        captures = ((order.get("purchase_units") or [{}])[0].get("payments") or {}).get("captures") or []
        capture = captures[0] if captures else {}
        cap_status = capture.get("status")
        amount = capture.get("amount") or {}
        currency = amount.get("currency_code")
        minor = to_minor(Decimal(amount["value"]), currency) if amount.get("value") and currency else None
        mapping = {"COMPLETED": "succeeded", "REFUNDED": "refunded", "PARTIALLY_REFUNDED": "succeeded", "DECLINED": "failed", "FAILED": "failed"}
        return VerifiedPayment(
            status=mapping.get(cap_status, "pending"),
            amount_minor=minor,
            currency=currency,
            provider_payment_id=capture.get("id", ""),
            raw_status=f"{status}/{cap_status}",
        )

    def return_hints(self, query: dict) -> dict:
        return {"token": query.get("token", "")[:64]}

    # --- webhooks --------------------------------------------------------------
    def parse_webhook(self, request) -> WebhookNotification:
        webhook_id = self.config.get("WEBHOOK_ID")
        if not webhook_id:
            raise InvalidWebhook("PAYPAL_WEBHOOK_ID absent")
        try:
            event = json.loads(request.body)
        except ValueError as exc:
            raise InvalidWebhook("JSON invalide") from exc
        h = request.headers
        verification = {
            "auth_algo": h.get("PAYPAL-AUTH-ALGO", ""),
            "cert_url": h.get("PAYPAL-CERT-URL", ""),
            "transmission_id": h.get("PAYPAL-TRANSMISSION-ID", ""),
            "transmission_sig": h.get("PAYPAL-TRANSMISSION-SIG", ""),
            "transmission_time": h.get("PAYPAL-TRANSMISSION-TIME", ""),
            "webhook_id": webhook_id,
            "webhook_event": event,
        }
        if not all(verification[k] for k in ("auth_algo", "cert_url", "transmission_id", "transmission_sig")):
            raise InvalidWebhook("en-têtes de signature PayPal manquants")
        try:
            result = self._request("POST", "/v1/notifications/verify-webhook-signature", body=verification)
        except ProviderError as exc:
            raise InvalidWebhook("vérification PayPal impossible") from exc
        if result.get("verification_status") != "SUCCESS":
            raise InvalidWebhook("signature PayPal refusée")

        resource = event.get("resource") or {}
        note = WebhookNotification(event_id=event.get("id") or f"pp-{time.time_ns()}", payload={"type": event.get("event_type")})
        etype = event.get("event_type", "")
        if etype.startswith("CHECKOUT.ORDER."):
            note.provider_reference = resource.get("id", "")
        elif etype.startswith("PAYMENT.CAPTURE."):
            note.provider_payment_id = resource.get("id", "")
            related = (resource.get("supplementary_data") or {}).get("related_ids") or {}
            note.provider_reference = related.get("order_id", "")
            note.reference = resource.get("custom_id", "") or resource.get("invoice_id", "")
        return note


def build(config=None) -> PayPalProvider:
    return PayPalProvider(config or settings.PAYMENTS["PAYPAL"])
