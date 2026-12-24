"""Choix du fournisseur selon le moyen de paiement et la devise."""

from dataclasses import dataclass

from django.conf import settings

from apps.core.money import CURRENCIES

from .providers import get_provider, sandbox_enabled

METHODS = {
    "card": {
        "label": "Carte bancaire",
        "short": "Carte",
        "icon": "card",
        "detail": "Visa, Mastercard, Apple Pay, Google Pay",
        "logos": ["visa", "mastercard", "applepay", "googlepay"],
    },
    "paypal": {"label": "PayPal", "short": "PayPal", "icon": "paypal", "detail": "Compte PayPal ou carte via PayPal", "logos": ["paypal"]},
    "mobile_money": {
        "label": "Mobile Money",
        "short": "Mobile Money",
        "icon": "phone",
        "detail": "Orange Money, MTN MoMo : validez sur votre téléphone",
        "logos": ["orange-money", "mtn-momo"],
    },
    "wave": {"label": "Wave", "short": "Wave", "icon": "wave", "detail": "Validez dans l'application Wave", "logos": ["wave"]},
    "crypto": {"label": "Cryptomonnaies", "short": "Crypto", "icon": "coin", "detail": "Bitcoin, USDT, USDC, Ethereum", "logos": ["bitcoin", "tether", "ethereum"]},
    "bank_transfer": {"label": "Virement bancaire", "short": "Virement", "icon": "bank", "detail": "Depuis votre banque, avec une référence unique", "logos": ["bank"]},
}


@dataclass
class MethodOption:
    code: str
    label: str
    detail: str
    provider: str


def _candidates(method: str) -> list[str]:
    names = list(settings.PAYMENTS["ROUTING"].get(method, []))
    if sandbox_enabled():
        names.append("sandbox")  # en dernier : un vrai fournisseur configuré passe toujours avant
    return names


def pick_provider(method: str, currency: str, amount_minor: int | None = None):
    for name in _candidates(method):
        provider = get_provider(name)
        if not (provider.is_configured() and provider.supports(method, currency)):
            continue
        if amount_minor is not None and not provider.supports_amount(currency, amount_minor):
            continue
        return provider
    return None


def available_methods(currency: str) -> list[MethodOption]:
    options = []
    for code, meta in METHODS.items():
        provider = pick_provider(code, currency)
        if provider:
            options.append(MethodOption(code, meta["label"], meta["detail"], provider.name))
    return options


def methods_by_currency() -> dict[str, list[str]]:
    """Pour l'interface : quels moyens afficher pour chaque devise."""
    return {code: [m.code for m in available_methods(code)] for code in CURRENCIES}


def method_available(method: str) -> bool:
    """Ce moyen de paiement est-il proposé dans au moins une devise ?"""
    return any(pick_provider(method, code) for code in CURRENCIES)


def available_currencies() -> list[str]:
    return [code for code, methods in methods_by_currency().items() if methods]
