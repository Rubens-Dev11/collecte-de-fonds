"""
Taux de change indicatifs.

Ils servent à afficher la progression d'un projet (dons reçus en plusieurs
devises), le convertisseur et l'équivalent d'un don dans la devise de
l'association. Ils n'interviennent JAMAIS dans la comptabilité ni dans le
montant débité : le donateur paie exactement le montant affiché, dans la devise
qu'il a choisie.

Les taux sont stockés par rapport à l'euro (1 EUR = x devise). Le franc CFA a
une parité fixe avec l'euro : elle sert aussi à contrôler la source.
"""

import logging
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from apps.core.audit import log_event
from apps.core.http import provider_session, timeout
from apps.core.money import iso_exponent

logger = logging.getLogger("apps.rates")

CACHE_KEY = "rates:eur-table:v1"
CACHE_SECONDS = 600
FIXED_EUR_XAF = Decimal("655.957")
_CODE_RE = re.compile(r"^[A-Z]{3}$")
_MAX_RATE = Decimal("1000000000")


class RatesError(Exception):
    pass


# --- lecture ---------------------------------------------------------------
def rate_table() -> dict[str, Decimal]:
    """Taux par rapport à l'euro : 1 EUR = table[code] unités de `code`."""
    table = cache.get(CACHE_KEY)
    if table is None:
        table = _build_table()
        cache.set(CACHE_KEY, table, CACHE_SECONDS)
    return table


def _build_table() -> dict[str, Decimal]:
    from .models import ExchangeRate

    table = {"EUR": Decimal(1)}
    pending = [r for r in ExchangeRate.objects.values_list("base", "quote", "rate") if r[2] and r[2] > 0]
    # Plusieurs passes : une paire qui ne touche pas l'euro se résout par une autre devise connue.
    for _ in range(4):
        rest = []
        for base, quote, rate in pending:
            if base in table and quote not in table:
                table[quote] = table[base] * rate
            elif quote in table and base not in table:
                table[base] = table[quote] / rate
            elif base not in table and quote not in table:
                rest.append((base, quote, rate))
        if not rest or len(rest) == len(pending):
            break
        pending = rest
    return table


def invalidate() -> None:
    cache.delete(CACHE_KEY)


def known_codes() -> list[str]:
    return sorted(rate_table())


def convert_major(amount: Decimal, from_code: str, to_code: str) -> Decimal | None:
    if from_code == to_code:
        return amount
    table = rate_table()
    a, b = table.get(from_code), table.get(to_code)
    if a is None or b is None:
        return None
    return amount / a * b


def convert(minor: int, from_code: str, to_code: str) -> int | None:
    """Conversion indicative d'un montant en unités mineures. None si un taux manque."""
    if from_code == to_code:
        return minor
    major = Decimal(int(minor)) / (Decimal(10) ** iso_exponent(from_code))
    result = convert_major(major, from_code, to_code)
    if result is None:
        return None
    return int((result * (Decimal(10) ** iso_exponent(to_code))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def last_update():
    from .models import ExchangeRate

    row = ExchangeRate.objects.filter(is_fixed=False).order_by("-updated_at").values_list("updated_at", flat=True).first()
    return row


# --- mise à jour -----------------------------------------------------------
def fetch_remote() -> dict[str, Decimal]:
    """Télécharge et valide les taux (base EUR). Lève RatesError si la réponse est douteuse."""
    url = settings.EXCHANGE_RATES["URL"]
    try:
        resp = provider_session().get(url, timeout=timeout())
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise RatesError("Source de taux injoignable.") from exc

    if not isinstance(data, dict) or data.get("result") != "success" or data.get("base_code") != "EUR":
        raise RatesError("Réponse inattendue de la source de taux.")
    raw = data.get("rates")
    if not isinstance(raw, dict):
        raise RatesError("Réponse inattendue de la source de taux.")

    rates: dict[str, Decimal] = {}
    for code, value in raw.items():
        if not isinstance(code, str) or not _CODE_RE.match(code) or code == "EUR" or isinstance(value, bool):
            continue
        try:
            rate = Decimal(str(value))
        except (InvalidOperation, ValueError):
            continue
        if rate.is_finite() and 0 < rate < _MAX_RATE:
            rates[code] = rate.quantize(Decimal("0.00000001"))

    # Contrôle de cohérence : la parité fixe EUR/XAF doit être respectée à 1 % près.
    xaf = rates.get("XAF")
    if xaf is None or abs(xaf - FIXED_EUR_XAF) / FIXED_EUR_XAF > Decimal("0.01"):
        raise RatesError("Source de taux incohérente (parité EUR/XAF non respectée).")
    if len(rates) < 20:
        raise RatesError("Trop peu de taux dans la réponse.")
    return rates


def apply_rates(rates: dict[str, Decimal], *, source: str = "", force: bool = False) -> dict:
    """Enregistre les taux. Une variation brutale (> MAX_CHANGE) est refusée sauf `force`."""
    from .models import ExchangeRate

    max_change = Decimal(str(settings.EXCHANGE_RATES["MAX_CHANGE"]))
    created = updated = 0
    rejected: list[str] = []
    with transaction.atomic():
        existing = {r.quote: r for r in ExchangeRate.objects.select_for_update().filter(base="EUR")}
        for code, value in sorted(rates.items()):
            row = existing.get(code)
            if row is None:
                ExchangeRate.objects.create(base="EUR", quote=code, rate=value, source=source[:40])
                created += 1
                continue
            if row.is_fixed:
                continue  # parités fixes (franc CFA) : jamais écrasées
            if row.rate and abs(value - row.rate) / row.rate > max_change and not force:
                rejected.append(code)
                continue
            row.rate, row.source = value, source[:40]
            row.save(update_fields=["rate", "source", "updated_at"])
            updated += 1
    invalidate()
    if rejected:
        logger.warning("Taux refusés (variation trop forte) : %s", ", ".join(rejected))
        log_event("rates.change_rejected", level="warning", codes=rejected[:50])
    return {"created": created, "updated": updated, "rejected": rejected}


def update_from_source(*, force: bool = False) -> dict:
    rates = fetch_remote()
    return apply_rates(rates, source=settings.EXCHANGE_RATES["ATTRIBUTION"], force=force)
