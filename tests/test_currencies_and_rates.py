"""Devises de paiement, taux de change, convertisseur et routage par montant."""

from decimal import Decimal

import pytest
import responses
from django.test import RequestFactory
from django.urls import reverse

from apps.core.geo import guess_country, suggest_currency
from apps.core.models import AuditLog
from apps.core.money import CURRENCIES, format_major_any, iso_exponent, to_minor, validate_donation_amount
from apps.payments import rates
from apps.payments.models import ExchangeRate
from apps.payments.providers.stripe_provider import StripeProvider
from apps.payments.providers.wave import WaveProvider
from apps.payments.routing import available_currencies, pick_provider

pytestmark = pytest.mark.django_db
URL = "https://rates.test/latest/EUR"


def payload(**overrides):
    data = {
        "result": "success",
        "base_code": "EUR",
        "rates": {"EUR": 1, "XAF": 655.957, "XOF": 655.957, "USD": 1.1, "CAD": 1.55, "GBP": 0.85, "KRW": 1500.25},
    }
    data["rates"].update({f"Q{c}{c}": 2 for c in "ABCDEFGHIJKLMNOPQRSTUV"})  # assez de devises
    data.update(overrides)
    return data


@pytest.fixture
def rates_url(settings):
    settings.EXCHANGE_RATES = {**settings.EXCHANGE_RATES, "URL": URL}
    return URL


# ---------------------------------------------------------------------------
# Devises
# ---------------------------------------------------------------------------
def test_every_currency_is_consistent():
    for code, cur in CURRENCIES.items():
        assert len(code) == 3 and cur.min_amount < cur.max_amount
        for preset in cur.suggested:
            validate_donation_amount(to_minor(preset, code), code)  # les montants suggérés sont valides


def test_diaspora_currencies_payable_in_sandbox():
    payable = available_currencies()
    for code in ("CAD", "USD", "EUR", "GBP", "CHF", "XAF", "XOF"):
        assert code in payable


def test_iso_exponents_and_generic_format():
    assert iso_exponent("JPY") == 0 and iso_exponent("KWD") == 3 and iso_exponent("KRW") == 0
    assert format_major_any(Decimal("1234.5"), "KRW") == "1\u202f235\u202fKRW"
    assert format_major_any(Decimal("65595.7"), "XAF") == "65\u202f596\u202fFCFA"


def test_stripe_caps_amounts_and_routing_falls_back(settings):
    stripe = StripeProvider({"SECRET_KEY": "sk_test_x"})
    assert stripe.supports_amount("NGN", 99_999_999)
    assert not stripe.supports_amount("NGN", 100_000_000)
    settings.PAYMENTS = {**settings.PAYMENTS, "STRIPE": {"SECRET_KEY": "sk_test_x", "WEBHOOK_SECRET": "whsec_x"}}
    assert pick_provider("card", "NGN", 50_000_00).name == "stripe"
    assert pick_provider("card", "NGN", 9_000_000_00).name != "stripe"


def test_wave_currency_follows_account_setting():
    assert WaveProvider({"API_KEY": "k", "CURRENCIES": ["XAF"]}).supports("wave", "XAF")
    assert not WaveProvider({"API_KEY": "k", "CURRENCIES": ["XAF"]}).supports("wave", "XOF")


# ---------------------------------------------------------------------------
# Pays du donateur
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "meta,country",
    [
        ({"HTTP_ACCEPT_LANGUAGE": "fr-CA,fr;q=0.9,en;q=0.8"}, "CA"),
        ({"HTTP_ACCEPT_LANGUAGE": "fr"}, ""),
        ({"HTTP_CF_IPCOUNTRY": "us", "HTTP_ACCEPT_LANGUAGE": "fr-FR"}, "US"),
        ({"HTTP_CF_IPCOUNTRY": "XX", "HTTP_ACCEPT_LANGUAGE": "de-DE"}, "DE"),
        ({"HTTP_ACCEPT_LANGUAGE": "<script>"}, ""),
    ],
)
def test_guess_country(meta, country):
    assert guess_country(RequestFactory().get("/", **meta)) == country


def test_suggest_currency_falls_back_to_close_currency():
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="sv-SE")
    assert suggest_currency(request, ["XAF", "EUR", "USD"], "XAF") == "EUR"  # pas de SEK : euro
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="ja-JP")
    assert suggest_currency(request, ["XAF", "USD"], "XAF") == "USD"
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="fr-CI")
    assert suggest_currency(request, ["XAF", "USD"], "XAF") == "XAF"  # Afrique : devise du projet


# ---------------------------------------------------------------------------
# Taux de change
# ---------------------------------------------------------------------------
@responses.activate
def test_update_rates_from_source(rates_url):
    responses.get(rates_url, json=payload())
    summary = rates.update_from_source()
    assert summary["created"] >= 5 and not summary["rejected"]
    assert ExchangeRate.objects.get(base="EUR", quote="CAD").rate == Decimal("1.55")
    assert ExchangeRate.objects.get(base="EUR", quote="XAF").is_fixed  # parité fixe intacte
    # Conversion croisée par l'euro : 100 CAD -> XAF
    assert rates.convert(10_000, "CAD", "XAF") == 42_320
    assert rates.convert(100, "USD", "KRW") == 1364


@responses.activate
@pytest.mark.parametrize(
    "bad",
    [
        payload(result="error"),
        payload(base_code="USD"),
        {"result": "success", "base_code": "EUR", "rates": {"XAF": 700, **{f"Q{c}{c}": 2 for c in "ABCDEFGHIJKLMNOPQRSTUV"}}},
        {"result": "success", "base_code": "EUR", "rates": {"XAF": 655.957, "USD": 1.1}},
        {"result": "success", "base_code": "EUR", "rates": "nope"},
    ],
)
def test_suspicious_source_is_refused(rates_url, bad):
    responses.get(rates_url, json=bad)
    with pytest.raises(rates.RatesError):
        rates.update_from_source()
    assert not ExchangeRate.objects.filter(quote="USD").exists()


@responses.activate
def test_source_unreachable(rates_url):
    responses.get(rates_url, status=500)
    with pytest.raises(rates.RatesError):
        rates.update_from_source()


def test_brutal_change_is_rejected_unless_forced():
    rates.apply_rates({"USD": Decimal("1.10")})
    summary = rates.apply_rates({"USD": Decimal("5.00"), "XAF": Decimal("1")})
    assert summary["rejected"] == ["USD"]
    assert ExchangeRate.objects.get(quote="USD").rate == Decimal("1.10")
    assert ExchangeRate.objects.get(quote="XAF").rate == Decimal("655.957")  # jamais écrasé
    assert AuditLog.objects.filter(action="rates.change_rejected").exists()
    rates.apply_rates({"USD": Decimal("5.00")}, force=True)
    assert ExchangeRate.objects.get(quote="USD").rate == Decimal("5.00")


def test_rate_cache_is_invalidated_on_change():
    assert rates.convert(100, "EUR", "USD") is None
    rates.apply_rates({"USD": Decimal("1.10")})
    assert rates.convert(100, "EUR", "USD") == 110


def test_project_progress_counts_foreign_donations(campaign, donation_factory):
    from apps.payments.providers import VerifiedPayment
    from apps.payments.services import apply_verified_status

    rates.apply_rates({"CAD": Decimal("1.5")})
    d = donation_factory(amount_minor=10_000, currency="CAD", method="card")  # 100 CAD
    apply_verified_status(d.pk, VerifiedPayment("succeeded", 10_000, "CAD"))
    progress = campaign.progress()
    assert progress["total_minor"] == 43_730  # 100 / 1,5 × 655,957
    assert progress["is_estimate"] and not progress["unconverted"]


# ---------------------------------------------------------------------------
# Convertisseur
# ---------------------------------------------------------------------------
def test_converter_page_server_side(client):
    rates.apply_rates({"CAD": Decimal("1.5"), "KRW": Decimal("1500")})
    resp = client.get(reverse("converter"), {"amount": "100", "source": "EUR", "target": "XAF"})
    assert resp.status_code == 200
    body = resp.content.decode()
    assert "65\u202f596\u202fFCFA" in body
    assert 'id="converter-rates"' in body
    assert "KRW" in body  # devises hors paiement disponibles dans le convertisseur


def test_converter_accepts_french_decimal_and_rejects_junk(client):
    resp = client.get(reverse("converter"), {"amount": "1,5", "source": "EUR", "target": "XAF"})
    assert "984\u202fFCFA" in resp.content.decode()
    resp = client.get(reverse("converter"), {"amount": "1e400", "source": "EUR", "target": "ZZZ"})
    assert resp.status_code == 200


def test_converter_defaults_to_donor_currency(client):
    rates.apply_rates({"CAD": Decimal("1.5")})
    resp = client.get(reverse("converter"), HTTP_ACCEPT_LANGUAGE="fr-CA")
    form = resp.context["converter"]["form"]
    assert form["source"].value() == "CAD" and form["target"].value() == "XAF"
