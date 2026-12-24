"""
Montants et devises.

Règle d'or : tous les montants sont stockés en ENTIERS, en unités mineures de
la devise (centimes pour EUR/USD, francs pour XAF/XOF qui n'ont pas de
décimales). Aucun float n'intervient jamais dans un calcul d'argent.

CURRENCIES liste les devises dans lesquelles un don peut être PAYÉ (un
fournisseur doit encore l'accepter, voir payments.routing). Le convertisseur,
lui, affiche toutes les devises du monde (voir payments.rates).
"""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.core.exceptions import ValidationError

NBSP = "\u202f"  # espace fine insécable (séparateur de milliers en français)

# Décimales ISO 4217 des devises qui n'en ont pas deux (pour le convertisseur).
_ZERO_DECIMAL = {
    "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "UYI", "VND", "VUV", "XAF", "XOF", "XPF",
}
_THREE_DECIMAL = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}
_CODE_RE = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class Currency:
    code: str
    exponent: int  # nombre de décimales
    symbol: str
    name: str
    min_amount: int  # en unités majeures
    max_amount: int  # en unités majeures
    step: int = 1  # pas minimal en unités majeures (5 pour les francs CFA)
    symbol_before: bool = False
    presets: tuple[int, ...] = ()  # montants suggérés, en unités majeures

    @property
    def suggested(self) -> tuple[int, ...]:
        return self.presets or tuple(self.min_amount * k for k in (10, 25, 50, 100))


_C = Currency
CURRENCIES: dict[str, Currency] = {
    c.code: c
    for c in [
        # Afrique
        _C("XAF", 0, "FCFA", "Franc CFA (CEMAC)", 100, 5_000_000, step=5, presets=(2000, 5000, 10000, 25000)),
        _C("XOF", 0, "FCFA", "Franc CFA (UEMOA)", 100, 5_000_000, step=5, presets=(2000, 5000, 10000, 25000)),
        _C("NGN", 2, "₦", "Naira nigérian", 500, 10_000_000, symbol_before=True, presets=(5000, 10000, 25000, 50000)),
        _C("GHS", 2, "GH₵", "Cedi ghanéen", 10, 100_000, presets=(50, 100, 250, 500)),
        _C("KES", 2, "KSh", "Shilling kényan", 50, 990_000, presets=(500, 1000, 2500, 5000)),
        _C("ZAR", 2, "R", "Rand sud-africain", 20, 200_000, symbol_before=True, presets=(200, 500, 1000, 2000)),
        _C("MAD", 2, "DH", "Dirham marocain", 10, 100_000),
        _C("EGP", 2, "E£", "Livre égyptienne", 50, 500_000, presets=(500, 1000, 2500, 5000)),
        _C("RWF", 0, "FRw", "Franc rwandais", 500, 15_000_000, presets=(5000, 10000, 25000, 50000)),
        _C("UGX", 0, "USh", "Shilling ougandais", 1000, 40_000_000, presets=(10000, 25000, 50000, 100000)),
        _C("TZS", 2, "TSh", "Shilling tanzanien", 1000, 30_000_000, presets=(10000, 25000, 50000, 100000)),
        _C("CDF", 2, "FC", "Franc congolais", 1000, 30_000_000, presets=(10000, 25000, 50000, 100000)),
        _C("GNF", 0, "FG", "Franc guinéen", 5000, 90_000_000, presets=(50000, 100000, 250000, 500000)),
        _C("ZMW", 2, "ZK", "Kwacha zambien", 20, 300_000, presets=(200, 500, 1000, 2000)),
        # Europe
        _C("EUR", 2, "€", "Euro", 1, 10_000),
        _C("GBP", 2, "£", "Livre sterling", 1, 10_000, symbol_before=True),
        _C("CHF", 2, "CHF", "Franc suisse", 1, 10_000),
        _C("SEK", 2, "kr", "Couronne suédoise", 10, 100_000),
        _C("NOK", 2, "kr", "Couronne norvégienne", 10, 100_000),
        _C("DKK", 2, "kr", "Couronne danoise", 10, 75_000),
        _C("PLN", 2, "zł", "Złoty polonais", 5, 40_000, presets=(50, 100, 200, 500)),
        _C("CZK", 2, "Kč", "Couronne tchèque", 25, 250_000, presets=(250, 500, 1000, 2500)),
        _C("RON", 2, "lei", "Leu roumain", 5, 50_000, presets=(50, 100, 200, 500)),
        _C("TRY", 2, "₺", "Livre turque", 50, 500_000, presets=(500, 1000, 2500, 5000)),
        # Amériques
        _C("USD", 2, "$", "Dollar américain", 1, 10_000, symbol_before=True),
        _C("CAD", 2, "$ CA", "Dollar canadien", 1, 15_000),
        _C("MXN", 2, "MX$", "Peso mexicain", 20, 200_000, presets=(200, 500, 1000, 2000)),
        _C("BRL", 2, "R$", "Réal brésilien", 5, 60_000, symbol_before=True, presets=(50, 100, 250, 500)),
        # Asie, Océanie, Moyen-Orient
        _C("AUD", 2, "$ AU", "Dollar australien", 2, 15_000, presets=(20, 50, 100, 200)),
        _C("NZD", 2, "$ NZ", "Dollar néo-zélandais", 2, 20_000, presets=(20, 50, 100, 200)),
        _C("JPY", 0, "¥", "Yen japonais", 100, 1_500_000, presets=(1000, 2500, 5000, 10000)),
        _C("CNY", 2, "CN¥", "Yuan chinois", 10, 80_000),
        _C("HKD", 2, "HK$", "Dollar de Hong Kong", 10, 80_000),
        _C("SGD", 2, "S$", "Dollar de Singapour", 2, 15_000, presets=(20, 50, 100, 200)),
        _C("INR", 2, "₹", "Roupie indienne", 100, 900_000, symbol_before=True),
        _C("AED", 2, "AED", "Dirham des Émirats", 5, 40_000, presets=(50, 100, 200, 500)),
        _C("SAR", 2, "SAR", "Riyal saoudien", 5, 40_000, presets=(50, 100, 200, 500)),
        _C("QAR", 2, "QAR", "Riyal qatarien", 5, 40_000, presets=(50, 100, 200, 500)),
        _C("ILS", 2, "₪", "Shekel israélien", 5, 40_000, presets=(50, 100, 200, 500)),
    ]
}
del _C

CURRENCY_CHOICES = [(c.code, f"{c.code} — {c.name}") for c in CURRENCIES.values()]


class MoneyError(ValueError):
    pass


def get_currency(code: str) -> Currency:
    try:
        return CURRENCIES[code.upper()]
    except (KeyError, AttributeError) as exc:
        raise MoneyError(f"Devise non prise en charge : {code!r}") from exc


def validate_currency_code(value: str) -> None:
    """Validateur de champ : devise dans laquelle un don peut être payé."""
    if value not in CURRENCIES:
        raise ValidationError(f"Devise non prise en charge : {value}")


def validate_iso_code(value: str) -> None:
    """Validateur de champ : n'importe quel code ISO 4217 (trois lettres majuscules)."""
    if not _CODE_RE.match(value or ""):
        raise ValidationError("Code devise ISO à trois lettres attendu.")


def iso_exponent(code: str) -> int:
    if code in CURRENCIES:
        return CURRENCIES[code].exponent
    if code in _ZERO_DECIMAL:
        return 0
    if code in _THREE_DECIMAL:
        return 3
    return 2


def to_minor(amount, currency: str) -> int:
    """Montant majeur (Decimal ou chaîne) -> entier en unités mineures. Refuse les fractions impossibles."""
    cur = get_currency(currency)
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise MoneyError("Montant invalide.") from exc
    if not value.is_finite():
        raise MoneyError("Montant invalide.")
    scaled = value * (Decimal(10) ** cur.exponent)
    if scaled != scaled.to_integral_value():
        raise MoneyError(f"Le {cur.code} n'accepte que {cur.exponent} décimale(s).")
    return int(scaled)


def from_minor(minor: int, currency: str) -> Decimal:
    cur = get_currency(currency)
    return (Decimal(int(minor)) / (Decimal(10) ** cur.exponent)).quantize(
        Decimal(1).scaleb(-cur.exponent), rounding=ROUND_HALF_UP
    )


def major_str(minor: int, currency: str) -> str:
    """Représentation machine (ex. '25.00', '1000') pour les API des fournisseurs."""
    return format(from_minor(minor, currency), "f")


def _group(integer: str) -> str:
    groups = []
    while len(integer) > 3:
        groups.insert(0, integer[-3:])
        integer = integer[:-3]
    groups.insert(0, integer)
    return NBSP.join(groups)


def _format_major(value: Decimal, exponent: int) -> str:
    value = abs(value).quantize(Decimal(1).scaleb(-exponent), rounding=ROUND_HALF_UP)
    integer, _, frac = format(value, "f").partition(".")
    text = _group(integer)
    return text + ("," + frac if exponent else "")


def format_money(minor: int, currency: str) -> str:
    """Formatage français lisible : '10 000 FCFA', '25,50 €', '$12,00'."""
    cur = get_currency(currency)
    value = from_minor(minor, currency)
    sign = "-" if value < 0 else ""
    text = _format_major(value, cur.exponent)
    if cur.symbol_before:
        return f"{sign}{cur.symbol}{text}"
    return f"{sign}{text}{NBSP}{cur.symbol}"


def format_major_any(value: Decimal, code: str) -> str:
    """Pour le convertisseur : formate un montant majeur dans n'importe quelle devise ISO."""
    if code in CURRENCIES:
        cur = CURRENCIES[code]
        return format_money(int((value * (Decimal(10) ** cur.exponent)).to_integral_value(ROUND_HALF_UP)), code)
    sign = "-" if value < 0 else ""
    return f"{sign}{_format_major(value, iso_exponent(code))}{NBSP}{code}"


def validate_donation_amount(minor: int, currency: str) -> None:
    cur = get_currency(currency)
    factor = 10**cur.exponent
    if minor < cur.min_amount * factor:
        raise MoneyError(f"Montant minimum : {format_money(cur.min_amount * factor, cur.code)}.")
    if minor > cur.max_amount * factor:
        raise MoneyError(f"Montant maximum par don : {format_money(cur.max_amount * factor, cur.code)}.")
    if cur.step > 1 and minor % (cur.step * factor):
        raise MoneyError(f"Le montant doit être un multiple de {cur.step} {cur.symbol}.")
