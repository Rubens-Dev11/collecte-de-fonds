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
    return currency_for_country(guess_country(request), available, fallback)


def currency_for_country(country: str, available: list[str], fallback: str) -> str:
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


# ---------------------------------------------------------------------------
# Pays proposés dans « Payer depuis » (diaspora d'abord, puis Afrique, puis le reste)
# ---------------------------------------------------------------------------
COUNTRY_NAMES = {
    # Diaspora : Amérique du Nord et Europe
    "CA": "Canada", "US": "États-Unis", "FR": "France", "BE": "Belgique", "CH": "Suisse", "DE": "Allemagne",
    "GB": "Royaume-Uni", "IT": "Italie", "ES": "Espagne", "PT": "Portugal", "NL": "Pays-Bas", "LU": "Luxembourg",
    "IE": "Irlande", "AT": "Autriche", "SE": "Suède", "NO": "Norvège", "DK": "Danemark", "FI": "Finlande",
    "PL": "Pologne", "CZ": "Tchéquie", "RO": "Roumanie", "GR": "Grèce", "TR": "Turquie", "MC": "Monaco",
    # Afrique
    "CM": "Cameroun", "GA": "Gabon", "CG": "Congo", "CD": "RD Congo", "TD": "Tchad", "CF": "Centrafrique",
    "GQ": "Guinée équatoriale", "SN": "Sénégal", "CI": "Côte d'Ivoire", "BF": "Burkina Faso", "ML": "Mali",
    "NE": "Niger", "TG": "Togo", "BJ": "Bénin", "GN": "Guinée", "NG": "Nigeria", "GH": "Ghana", "KE": "Kenya",
    "RW": "Rwanda", "UG": "Ouganda", "TZ": "Tanzanie", "ZM": "Zambie", "ZA": "Afrique du Sud", "MA": "Maroc",
    "DZ": "Algérie", "TN": "Tunisie", "EG": "Égypte",
    # Reste du monde
    "MX": "Mexique", "BR": "Brésil", "HT": "Haïti", "AE": "Émirats arabes unis", "SA": "Arabie saoudite",
    "QA": "Qatar", "IL": "Israël", "CN": "Chine", "HK": "Hong Kong", "JP": "Japon", "IN": "Inde",
    "SG": "Singapour", "AU": "Australie", "NZ": "Nouvelle-Zélande",
}

COUNTRY_GROUPS = (
    ("Amérique du Nord", ("CA", "US")),
    ("Europe", ("FR", "BE", "CH", "DE", "GB", "IT", "ES", "PT", "NL", "LU", "IE", "AT", "SE", "NO", "DK", "FI",
                "PL", "CZ", "RO", "GR", "TR", "MC")),
    ("Afrique centrale", ("CM", "GA", "CG", "CD", "TD", "CF", "GQ")),
    ("Afrique de l'Ouest", ("SN", "CI", "BF", "ML", "NE", "TG", "BJ", "GN", "NG", "GH")),
    ("Reste de l'Afrique", ("KE", "RW", "UG", "TZ", "ZM", "ZA", "MA", "DZ", "TN", "EG")),
    ("Reste du monde", ("MX", "BR", "HT", "AE", "SA", "QA", "IL", "CN", "HK", "JP", "IN", "SG", "AU", "NZ")),
)


def flag(code: str) -> str:
    """Drapeau emoji à partir du code ISO (lettres régionales Unicode)."""
    code = (code or "").upper()
    if len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code)


def country_name(code: str) -> str:
    return COUNTRY_NAMES.get((code or "").upper(), code or "")


def country_choices() -> list:
    """Choix groupés pour un <select> Django."""
    return [("", "Choisir un pays")] + [
        (group, [(c, COUNTRY_NAMES[c]) for c in codes]) for group, codes in COUNTRY_GROUPS
    ]

