"""
Stripe Checkout (page hébergée par Stripe).

Cartes Visa, Mastercard, American Express, Apple Pay, Google Pay, etc.
Les données de carte ne transitent jamais par nos serveurs (PCI DSS SAQ A).
Nécessite une entité juridique dans un pays pris en charge par Stripe.
"""

import time

import stripe
from django.conf import settings

from apps.core.money import get_currency

from .base import CheckoutSession, InvalidWebhook, PaymentProvider, ProviderError, VerifiedPayment, WebhookNotification

# Devises de présentation Stripe parmi celles de l'application (apps.core.money).
# Exclues : UGX, GHS (traitements particuliers ou non proposés par Stripe).
STRIPE_CURRENCIES = {
    "USD", "CAD", "MXN", "BRL", "EUR", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "RON", "TRY",
    "AUD", "NZD", "JPY", "CNY", "HKD", "SGD", "INR", "AED", "SAR", "QAR", "ILS",
    "XAF", "XOF", "NGN", "KES", "ZAR", "MAD", "EGP", "RWF", "TZS", "CDF", "GNF", "ZMW",
}
# Stripe accepte au plus huit chiffres en unités mineures (99 999 999).
STRIPE_MAX_MINOR = 99_999_999


class StripeProvider(PaymentProvider):
    name = "stripe"
    label = "Stripe"
    capabilities = {"card": STRIPE_CURRENCIES}
    checkout_domains = ("checkout.stripe.com",)

    def is_configured(self) -> bool:
        return bool(self.config.get("SECRET_KEY"))

    def supports_amount(self, currency: str, amount_minor: int) -> bool:
        return amount_minor <= STRIPE_MAX_MINOR

    @property
    def client(self) -> stripe.StripeClient:
        return stripe.StripeClient(self.config["SECRET_KEY"], max_network_retries=2)

    def create_checkout(self, donation, urls) -> CheckoutSession:
        # Stripe exprime les montants en unités mineures, francs CFA compris (devise sans décimales).
        get_currency(donation.currency)
        params = {
            "mode": "payment",
            "submit_type": "donate",
            "client_reference_id": donation.reference,
            "customer_email": donation.donor_email,
            "line_items": [
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": donation.currency.lower(),
                        "unit_amount": donation.amount_minor,
                        "product_data": {"name": f"Don — {donation.campaign.title}"[:250]},
                    },
                }
            ],
            "metadata": {"donation_reference": donation.reference},
            "payment_intent_data": {"metadata": {"donation_reference": donation.reference}},
            "success_url": urls.return_url,
            "cancel_url": urls.cancel_url,
            "expires_at": int(time.time()) + 60 * 60,
        }
        try:
            session = self.client.v1.checkout.sessions.create(
                params=params, options={"idempotency_key": f"checkout-{donation.reference}"}
            )
        except stripe.StripeError as exc:
            raise ProviderError(f"Stripe : {exc.user_message or 'erreur'}") from exc
        return CheckoutSession(checkout_url=session.url, provider_reference=session.id)

    def fetch_status(self, donation, hints=None) -> VerifiedPayment:
        if not donation.provider_reference:
            return VerifiedPayment(status="pending")
        try:
            session = self.client.v1.checkout.sessions.retrieve(
                donation.provider_reference, params={"expand": ["payment_intent.latest_charge"]}
            )
        except stripe.StripeError as exc:
            raise ProviderError("Stripe injoignable") from exc

        if session.client_reference_id != donation.reference:
            raise ProviderError("Stripe : session sans rapport avec ce don")

        pi = session.payment_intent
        pi_id = pi.id if pi and not isinstance(pi, str) else (pi or "")
        charge = getattr(pi, "latest_charge", None) if pi and not isinstance(pi, str) else None
        amount = session.amount_total
        currency = (session.currency or "").upper()

        if charge is not None and not isinstance(charge, str) and charge.refunded:
            status = "refunded"
        elif session.status == "complete" and session.payment_status == "paid":
            status = "succeeded"
        elif session.status == "expired":
            status = "expired"
        else:
            status = "pending"
        return VerifiedPayment(
            status=status,
            amount_minor=amount,
            currency=currency,
            provider_payment_id=pi_id,
            raw_status=f"{session.status}/{session.payment_status}",
        )

    def parse_webhook(self, request) -> WebhookNotification:
        secret = self.config.get("WEBHOOK_SECRET")
        if not secret:
            raise InvalidWebhook("secret de webhook Stripe absent")
        try:
            event = stripe.Webhook.construct_event(
                request.body, request.headers.get("Stripe-Signature", ""), secret
            )
        except (ValueError, stripe.SignatureVerificationError) as exc:
            raise InvalidWebhook("signature Stripe invalide") from exc

        # StripeObject n'est plus un dict (SDK >= 13) : on travaille sur une copie en dict.
        obj = event.data.object.to_dict()
        note = WebhookNotification(event_id=event.id, payload={"type": event.type})
        if event.type.startswith("checkout.session."):
            note.provider_reference = obj.get("id", "")
            note.reference = obj.get("client_reference_id") or ""
        elif event.type.startswith("charge."):
            pi = obj.get("payment_intent")
            note.provider_payment_id = pi if isinstance(pi, str) else (pi or {}).get("id", "")
        elif event.type.startswith("payment_intent."):
            note.provider_payment_id = obj.get("id", "")
            note.reference = (obj.get("metadata") or {}).get("donation_reference", "")
        return note


def build(config=None) -> StripeProvider:
    return StripeProvider(config or settings.PAYMENTS["STRIPE"])
