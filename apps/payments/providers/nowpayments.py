"""
NOWPayments — dons en cryptomonnaies (Bitcoin, USDT, USDC, Ethereum… plus de 300 actifs).

Documentation : https://documenter.getpostman.com/view/7907941/2s93JusNJt

Parcours : on crée une facture (POST /v1/invoice) au prix du don dans une devise
classique (USD, EUR…). Le donateur choisit sa crypto sur la page NOWPayments,
qui convertit au cours du moment et envoie les fonds vers le portefeuille de
l'association.

Sécurité :
- La notification (IPN) est signée : en-tête x-nowpayments-sig = HMAC-SHA512,
  avec la clé IPN, du corps JSON trié par clés. Elle ne sert que de déclencheur.
- Le statut est ensuite relu avec notre clé d'API (GET /v1/payment/{payment_id}),
  et doit porter notre référence (order_id) et le prix exact du don.
- Un paiement partiel (le donateur a envoyé moins que prévu) n'est jamais compté :
  il est signalé à l'équipe, qui décide d'un remboursement.

Seul le paiement relu côté serveur fait foi. NOWPayments ne transmet pas d'identifiant
au retour du donateur : la confirmation arrive par la notification IPN, d'où l'obligation
de configurer NOWPAYMENTS_IPN_SECRET (contrôle système).
"""

import hashlib
import hmac
import json
from decimal import Decimal

import requests
from django.conf import settings

from apps.core.http import provider_session, timeout
from apps.core.money import MoneyError, major_str, to_minor

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, ProviderError, VerifiedPayment, WebhookNotification

DEFAULT_API = "https://api.nowpayments.io/v1"

STATUS_MAP = {
    "waiting": "pending",
    "confirming": "pending",
    "confirmed": "pending",  # confirmé sur la blockchain, pas encore arrivé dans le portefeuille
    "sending": "pending",
    "partially_paid": "pending",  # signalé à l'équipe, jamais compté
    "finished": "succeeded",
    "failed": "failed",
    "refunded": "refunded",
    "expired": "expired",
}


class NowPaymentsProvider(PaymentProvider):
    name = "nowpayments"
    label = "NOWPayments"
    checkout_domains = ("nowpayments.io",)

    @property
    def capabilities(self) -> dict[str, set[str]]:
        # Devise dans laquelle la facture est libellée (le donateur paie ensuite en crypto).
        return {"crypto": set(self.config.get("CURRENCIES") or ["USD", "EUR"])}

    @property
    def api(self) -> str:
        return (self.config.get("API_URL") or DEFAULT_API).rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.config.get("API_KEY"))

    def _headers(self) -> dict:
        return {"x-api-key": self.config["API_KEY"], "Content-Type": "application/json"}

    def create_checkout(self, donation, urls) -> CheckoutSession:
        body = {
            "price_amount": _json_number(major_str(donation.amount_minor, donation.currency)),
            "price_currency": donation.currency.lower(),
            "order_id": donation.reference,
            "order_description": f"Don — {donation.campaign.title}"[:100],
            "ipn_callback_url": urls.notify_url,
            "success_url": urls.return_url,
            "cancel_url": urls.cancel_url,
            "partially_paid_url": urls.return_url,
            "is_fixed_rate": False,
            "is_fee_paid_by_user": False,
        }
        try:
            resp = provider_session().post(f"{self.api}/invoice", headers=self._headers(), json=body, timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("NOWPayments injoignable") from exc
        if resp.status_code >= 400 or not data.get("invoice_url") or not data.get("id"):
            raise ProviderError(f"NOWPayments : {data.get('message', 'refus')}")
        echoed = data.get("order_id")
        if echoed not in (None, "") and str(echoed) != donation.reference:
            raise ProviderError("NOWPayments : facture sans rapport avec ce don")
        return CheckoutSession(checkout_url=data["invoice_url"], provider_reference=str(data["id"]))

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        payment_id = str((hints or {}).get("payment_id") or donation.provider_payment_id or "")
        if not payment_id.isdigit():
            # Pas encore de paiement connu : la notification IPN nous le donnera.
            return VerifiedPayment(status="pending")
        try:
            resp = provider_session().get(f"{self.api}/payment/{payment_id}", headers=self._headers(), timeout=timeout())
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ProviderError("NOWPayments injoignable") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"NOWPayments : erreur {resp.status_code}")
        if str(data.get("order_id") or "") != donation.reference:
            raise ProviderError("NOWPayments : paiement sans rapport avec ce don")
        invoice_id = data.get("invoice_id")
        if invoice_id and donation.provider_reference and str(invoice_id) != donation.provider_reference:
            raise ProviderError("NOWPayments : paiement d'une autre facture")

        raw = str(data.get("payment_status") or "")
        status = STATUS_MAP.get(raw, "pending")
        currency = str(data.get("price_currency") or "").upper() or None
        try:
            minor = to_minor(str(data["price_amount"]), currency) if currency and data.get("price_amount") is not None else None
        except (MoneyError, KeyError):
            minor = None
        review = ""
        if raw == "partially_paid":
            review = (
                f"Paiement crypto partiel : {data.get('actually_paid')} {str(data.get('pay_currency') or '').upper()} "
                f"reçus sur {data.get('pay_amount')} attendus. Rembourser ou contacter le donateur."
            )
        return VerifiedPayment(
            status=status,
            amount_minor=minor,
            currency=currency,
            provider_payment_id=str(data.get("payment_id") or payment_id),
            raw_status=raw,
            review_reason=review,
        )

    def parse_webhook(self, request) -> WebhookNotification:
        secret = self.config.get("IPN_SECRET", "")
        if not secret:
            raise InvalidWebhook("NOWPAYMENTS_IPN_SECRET absent")
        verify_ipn_signature(request.headers.get("x-nowpayments-sig", ""), request.body, secret)
        try:
            data = json.loads(request.body)
        except ValueError as exc:
            raise InvalidWebhook("JSON invalide") from exc
        if not isinstance(data, dict) or not data.get("payment_id"):
            raise InvalidWebhook("notification sans payment_id")
        payment_id = str(data["payment_id"])
        status = str(data.get("payment_status") or "")
        return WebhookNotification(
            event_id=f"{payment_id}:{status}:{data.get('updated_at') or ''}",
            reference=str(data.get("order_id") or ""),
            provider_reference=str(data.get("invoice_id") or ""),
            provider_payment_id=payment_id,
            hints={"payment_id": payment_id},
            payload={"payment_status": status},
        )


def _json_number(value: str):
    amount = Decimal(value)
    return int(amount) if amount == amount.to_integral_value() else float(amount)


# ---------------------------------------------------------------------------
# Signature IPN
# ---------------------------------------------------------------------------
class _Number(str):
    """Nombre JSON conservé tel qu'il a été écrit, pour reproduire JSON.stringify à l'identique."""


def _canonical(value) -> str:
    if isinstance(value, dict):
        items = sorted(value.items())
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _canonical(v) for k, v in items) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_canonical(v) for v in value) + "]"
    if isinstance(value, _Number):
        return str.__str__(value)
    return json.dumps(value, ensure_ascii=False)


def canonical_body(body: bytes) -> str:
    """Corps trié par clés (récursivement), sérialisé comme JSON.stringify : sans espaces."""
    try:
        data = json.loads(body, parse_float=_Number, parse_int=_Number)
    except ValueError as exc:
        raise InvalidWebhook("JSON invalide") from exc
    return _canonical(data)


def ipn_signature(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), canonical_body(body).encode(), hashlib.sha512).hexdigest()


def verify_ipn_signature(header: str, body: bytes, secret: str) -> None:
    if not header:
        raise InvalidWebhook("en-tête x-nowpayments-sig absent")
    if not hmac.compare_digest(ipn_signature(body, secret), header.strip().lower()):
        raise InvalidWebhook("signature NOWPayments invalide")


def build(config=None) -> NowPaymentsProvider:
    return NowPaymentsProvider(config or settings.PAYMENTS["NOWPAYMENTS"])
