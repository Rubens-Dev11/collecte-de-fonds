"""
CinetPay (Afrique de l'Ouest et centrale) : Orange Money, MTN MoMo, Moov,
Wave, cartes Visa/Mastercard, en XAF et XOF.

La notification (IPN) envoyée par CinetPay ne contient pas de statut fiable :
elle déclenche simplement l'appel serveur /v2/payment/check, authentifié par
notre clé, qui fait foi. La vérification du jeton HMAC « x-token » est une
défense supplémentaire, à activer (CINETPAY_VERIFY_HMAC=True) après l'avoir
validée sur une notification réelle de votre compte.
"""

import hashlib
import hmac
import re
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
    split_name,
)

API = "https://api-checkout.cinetpay.com/v2"

CHANNELS = {"mobile_money": "MOBILE_MONEY", "card": "CREDIT_CARD", "wave": "ALL"}

# Ordre de concaténation documenté par CinetPay pour le jeton x-token.
HMAC_FIELDS = (
    "cpm_site_id", "cpm_trans_id", "cpm_trans_date", "cpm_amount", "cpm_currency", "signature",
    "payment_method", "cel_phone_num", "cpm_phone_prefixe", "cpm_language", "cpm_version",
    "cpm_payment_config", "cpm_page_action", "cpm_custom", "cpm_designation", "cpm_error_message",
)

_SAFE_TEXT = re.compile(r"[^0-9A-Za-zÀ-ÿ '\-]")


class CinetPayProvider(PaymentProvider):
    name = "cinetpay"
    label = "CinetPay"
    capabilities = {
        "mobile_money": {"XAF", "XOF", "CDF", "GNF"},
        "card": {"XAF", "XOF", "USD"},
        "wave": {"XOF", "XAF"},
    }
    checkout_domains = ("cinetpay.com",)

    def is_configured(self) -> bool:
        return bool(self.config.get("API_KEY") and self.config.get("SITE_ID"))

    def create_checkout(self, donation, urls) -> CheckoutSession:
        first, last = split_name(donation.donor_name)
        body = {
            "apikey": self.config["API_KEY"],
            "site_id": self.config["SITE_ID"],
            "transaction_id": donation.reference,
            "amount": int(from_minor(donation.amount_minor, donation.currency)),
            "currency": donation.currency,
            # CinetPay refuse certains caractères spéciaux dans la description.
            "description": _SAFE_TEXT.sub("", f"Don {donation.campaign.title}")[:100] or "Don",
            "notify_url": urls.notify_url,
            "return_url": urls.return_url,
            "channels": CHANNELS.get(donation.method, "ALL"),
            "lang": "fr",
            "metadata": donation.reference,
            "customer_name": _SAFE_TEXT.sub("", first)[:60] or "Donateur",
            "customer_surname": _SAFE_TEXT.sub("", last)[:60] or "Donateur",
            "customer_email": donation.donor_email,
            "customer_country": (donation.campaign.country or "CM").upper(),
        }
        try:
            resp = provider_session().post(f"{API}/payment", json=body, timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("CinetPay injoignable") from exc
        payload = data.get("data") or {}
        if str(data.get("code")) != "201" or not payload.get("payment_url"):
            raise ProviderError(f"CinetPay : {data.get('description') or data.get('message') or 'refus'}")
        return CheckoutSession(checkout_url=payload["payment_url"], provider_reference=payload.get("payment_token", ""))

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        body = {"apikey": self.config["API_KEY"], "site_id": self.config["SITE_ID"], "transaction_id": donation.reference}
        try:
            resp = provider_session().post(f"{API}/payment/check", json=body, timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("CinetPay injoignable") from exc

        payload = data.get("data") or {}
        raw = str(payload.get("status", "")).upper()
        status = {
            "ACCEPTED": "succeeded",
            "REFUSED": "failed",
            "CANCELED": "cancelled",
            "CANCELLED": "cancelled",
        }.get(raw, "pending")
        currency = payload.get("currency") or None
        minor = None
        if payload.get("amount") not in (None, "") and currency:
            minor = to_minor(Decimal(str(payload["amount"])), currency)
        return VerifiedPayment(
            status=status,
            amount_minor=minor,
            currency=currency,
            provider_payment_id=str(payload.get("operator_id") or payload.get("payment_method") or "")[:128],
            raw_status=raw or str(data.get("message", ""))[:64],
        )

    def parse_webhook(self, request) -> WebhookNotification:
        form = request.POST
        reference = form.get("cpm_trans_id", "")
        if not reference or form.get("cpm_site_id") != str(self.config.get("SITE_ID")):
            raise InvalidWebhook("notification CinetPay mal formée")
        if self.config.get("VERIFY_HMAC"):
            secret = self.config.get("SECRET_KEY", "")
            message = "".join(form.get(f, "") for f in HMAC_FIELDS)
            expected = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
            if not secret or not hmac.compare_digest(expected, request.headers.get("x-token", "")):
                raise InvalidWebhook("x-token CinetPay invalide")
        # Pas d'identifiant d'événement : on déduplique sur le contenu exact.
        event_id = "sha256:" + hashlib.sha256(request.body).hexdigest()
        return WebhookNotification(event_id=event_id, reference=reference, payload={"cpm_trans_id": reference})


def build(config=None) -> CinetPayProvider:
    return CinetPayProvider(config or settings.PAYMENTS["CINETPAY"])
