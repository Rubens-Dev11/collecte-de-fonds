"""Registre des fournisseurs de paiement."""

from django.conf import settings

from .base import (  # noqa: F401
    CheckoutSession,
    CheckoutUrls,
    InvalidWebhook,
    PaymentProvider,
    ProviderError,
    VerifiedPayment,
    WebhookNotification,
)


def _builders():
    from . import bank_transfer, btcpay, cinetpay, flutterwave, nowpayments, paypal, stripe_provider, wave
    from .sandbox import SandboxProvider

    return {
        "stripe": stripe_provider.build,
        "paypal": paypal.build,
        "flutterwave": flutterwave.build,
        "cinetpay": cinetpay.build,
        "wave": wave.build,
        "nowpayments": nowpayments.build,
        "btcpay": btcpay.build,
        "bank_transfer": bank_transfer.build,
        "sandbox": lambda: SandboxProvider(),
    }


def get_provider(name: str) -> PaymentProvider:
    builders = _builders()
    if name not in builders:
        raise KeyError(f"Fournisseur inconnu : {name}")
    return builders[name]()


def enabled_providers() -> dict[str, PaymentProvider]:
    result = {}
    for name in _builders():
        provider = get_provider(name)
        if provider.is_configured():
            result[name] = provider
    return result


def provider_names() -> list[str]:
    return list(_builders())


def sandbox_enabled() -> bool:
    return bool(settings.PAYMENTS["SANDBOX_ENABLED"])
