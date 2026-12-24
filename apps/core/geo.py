"""
Devise suggérée au donateur selon son pays.

Simple confort d'affichage (devise présélectionnée dans le formulaire) : un en-tête
falsifié ne change rien d'autre, le donateur peut toujours choisir sa devise.
Pays déduit de l'en-tête Cloudflare CF-IPCountry s'il existe, sinon de la région
de la langue du navigateur (fr-CA, en-US…).
"""

import re

COUNTRY_CURRENCY = {
    # Amériques
    "CA": "CAD", "US": "USD", "MX": "MXN", "BR": "BRL", "HT": "USD",
    # Europe (zone euro)
    **{c: "EUR" for c in (
        "FR", "BE", "DE", "IT", "ES", "PT", "NL", "IE", "AT", "FI", "LU", "GR", "SK", "SI", "EE", "LV", "LT",
        "MT", "CY", "HR", "BG", "MC", "AD", "SM", "VA", "ME", "XK", "RE", "GP", "MQ", "GF", "YT", "PM",
    )},
    "GB": "GBP", "CH": "CHF", "LI": "CHF", "SE": "SEK", "NO": "NOK", "DK": "DKK", "PL": "PLN", "CZ": "CZK",
    "RO": "RON", "TR": "TRY",
    # Afrique centrale (CEMAC) et de l'Ouest (UEMOA)
    **{c: "XAF" for c in ("CM", "GA", "CG", "TD", "CF", "GQ")},
    **{c: "XOF" for c in ("SN", "CI", "BF", "ML", "NE", "TG", "BJ", "GW")},
    "NG": "NGN", "GH": "GHS", "KE": "KES", "ZA": "ZAR", "MA": "MAD", "EG": "EGP", "RW": "RWF", "UG": "UGX",
    "TZ": "TZS", "CD": "CDF", "GN": "GNF", "ZM": "ZMW",
    # Asie, Océanie, Moyen-Orient
    "AU": "AUD", "NZ": "NZD", "JP": "JPY", "CN": "CNY", "HK": "HKD", "SG": "SGD", "IN": "INR",
    "AE": "AED", "SA": "SAR", "QA": "QAR", "IL": "ILS",
}

_AFRICA = {
    "CM", "GA", "CG", "TD", "CF", "GQ", "SN", "CI", "BF", "ML", "NE", "TG", "BJ", "GW", "NG", "GH", "KE", "ZA",
    "MA", "EG", "RW", "UG", "TZ", "CD", "GN", "ZM", "DZ", "TN", "ET", "MG", "BI", "MR", "LR", "SL", "GM", "CV",
}
_EUROPE = {c for c, cur in COUNTRY_CURRENCY.items() if cur in {"EUR", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "RON"}}
_LANG_REGION = re.compile(r"^[a-zA-Z]{2,3}[-_]([a-zA-Z]{2})$")


def guess_country(request) -> str:
    cf = (request.META.get("HTTP_CF_IPCOUNTRY") or "").strip().upper()
    if len(cf) == 2 and cf.isalpha() and cf not in ("XX", "T1"):
        return cf
    header = request.META.get("HTTP_ACCEPT_LANGUAGE", "")[:200]
    for part in header.split(","):
        tag = part.split(";")[0].strip()
        m = _LANG_REGION.match(tag)
        if m:
            return m.group(1).upper()
    return ""


def suggest_currency(request, available: list[str], fallback: str) -> str:
    """Devise du pays du donateur si on peut la payer, sinon une devise proche, sinon `fallback`."""
    country = guess_country(request)
    candidates = []
    if country in COUNTRY_CURRENCY:
        candidates.append(COUNTRY_CURRENCY[country])
    if country and country not in _AFRICA:
        candidates.append("EUR" if country in _EUROPE else "USD")
    candidates.append(fallback)
    for code in candidates:
        if code in available:
            return code
    return available[0] if available else fallback
