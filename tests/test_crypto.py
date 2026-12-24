"""Dons en cryptomonnaies : NOWPayments et BTCPay Server."""

import hashlib
import hmac
import json

import pytest
import responses
from django.core.checks import run_checks
from django.urls import reverse

from apps.payments import ledger
from apps.payments.models import Donation, WebhookEvent
from apps.payments.providers import InvalidWebhook, ProviderError, get_provider
from apps.payments.providers.btcpay import verify_btcpay_signature
from apps.payments.providers.nowpayments import canonical_body, ipn_signature, verify_ipn_signature
from apps.payments.routing import available_methods, pick_provider
from apps.payments.services import create_donation

pytestmark = pytest.mark.django_db

NP_CONF = {
    "API_KEY": "np-key",
    "IPN_SECRET": "np-ipn-secret",
    "API_URL": "https://api.nowpayments.io/v1",
    "CURRENCIES": ["USD", "EUR", "CAD"],
}
BTC_CONF = {
    "URL": "https://btcpay.association.example",
    "API_KEY": "btc-key",
    "STORE_ID": "STORE123",
    "WEBHOOK_SECRET": "btc-webhook-secret",
    "CURRENCIES": ["USD", "EUR"],
}
NP_API = NP_CONF["API_URL"]
BTC_API = BTC_CONF["URL"] + "/api/v1"


@pytest.fixture
def crypto(settings):
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": NP_CONF, "BTCPAY": BTC_CONF}


def np_payment(donation, **overrides):
    data = {
        "payment_id": 5524759814,
        "invoice_id": 4522625843,
        "payment_status": "finished",
        "price_amount": 50,
        "price_currency": "usd",
        "pay_amount": 49.9,
        "actually_paid": 49.9,
        "pay_currency": "usdttrc20",
        "order_id": donation.reference,
        "updated_at": "2026-12-24T10:00:00.000Z",
    }
    data.update(overrides)
    return data


def np_headers(body: bytes, secret=NP_CONF["IPN_SECRET"]):
    return {"HTTP_X_NOWPAYMENTS_SIG": ipn_signature(body, secret)}


def btc_headers(body: bytes, secret=BTC_CONF["WEBHOOK_SECRET"]):
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"HTTP_BTCPAY_SIG": f"sha256={sig}"}


def btc_invoice(donation, **overrides):
    data = {
        "id": "INV_1",
        "storeId": BTC_CONF["STORE_ID"],
        "amount": "50.00",
        "currency": "USD",
        "status": "Settled",
        "additionalStatus": "None",
        "metadata": {"orderId": donation.reference},
        "checkoutLink": BTC_CONF["URL"] + "/i/INV_1",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# Routage
# ---------------------------------------------------------------------------
def test_crypto_offered_only_in_configured_currencies(crypto):
    assert "crypto" in [m.code for m in available_methods("USD")]
    assert pick_provider("crypto", "USD").name == "nowpayments"  # premier dans l'ordre de préférence
    assert pick_provider("crypto", "XAF") is None


def test_btcpay_used_when_nowpayments_absent(settings):
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": {}, "BTCPAY": BTC_CONF}
    assert pick_provider("crypto", "EUR").name == "btcpay"


def test_crypto_hidden_without_provider(settings):
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": {}, "BTCPAY": {}}
    assert pick_provider("crypto", "USD") is None


# ---------------------------------------------------------------------------
# NOWPayments
# ---------------------------------------------------------------------------
class TestNowPaymentsSignature:
    def test_canonical_body_is_sorted_compact_and_keeps_numbers(self):
        body = b'{"b": 1.10, "a": {"z": 0.00001, "y": "\xc3\xa9"}, "c": [2, null, true]}'
        assert canonical_body(body) == '{"a":{"y":"é","z":0.00001},"b":1.10,"c":[2,null,true]}'

    def test_valid_signature(self):
        body = b'{"payment_id": 1, "order_id": "ABC"}'
        expected = hmac.new(b"s", b'{"order_id":"ABC","payment_id":1}', hashlib.sha512).hexdigest()
        verify_ipn_signature(expected, body, "s")

    def test_wrong_secret_rejected(self):
        body = b'{"payment_id": 1}'
        with pytest.raises(InvalidWebhook):
            verify_ipn_signature(ipn_signature(body, "autre"), body, "s")

    def test_tampered_body_rejected(self):
        sig = ipn_signature(b'{"price_amount": 5}', "s")
        with pytest.raises(InvalidWebhook):
            verify_ipn_signature(sig, b'{"price_amount": 5000}', "s")

    def test_missing_signature_rejected(self):
        with pytest.raises(InvalidWebhook):
            verify_ipn_signature("", b"{}", "s")


class TestNowPayments:
    @responses.activate
    def test_invoice_creation(self, crypto, campaign):
        responses.post(
            f"{NP_API}/invoice",
            json={"id": "4522625843", "invoice_url": "https://nowpayments.io/payment/?iid=4522625843", "order_id": None},
        )
        donation = create_donation(
            campaign=campaign, amount_minor=5000, currency="USD", method="crypto",
            donor_email="diaspora@example.org",
        )
        assert donation.provider == "nowpayments"
        assert donation.provider_reference == "4522625843"
        assert donation.checkout_url.startswith("https://nowpayments.io/")
        sent = json.loads(responses.calls[0].request.body)
        assert sent["price_amount"] == 50 and sent["price_currency"] == "usd"
        assert sent["order_id"] == donation.reference
        assert sent["ipn_callback_url"].endswith("/webhooks/nowpayments/")
        assert responses.calls[0].request.headers["x-api-key"] == "np-key"

    @responses.activate
    def test_signed_ipn_end_to_end_and_duplicate(self, client, crypto, donation_factory, campaign):
        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="nowpayments", provider_reference="4522625843")
        responses.get(f"{NP_API}/payment/5524759814", json=np_payment(donation))
        body = json.dumps(np_payment(donation)).encode()
        url = reverse("payment_webhook", args=["nowpayments"])
        resp = client.post(url, body, content_type="application/json", **np_headers(body))
        assert resp.status_code == 200
        donation.refresh_from_db()
        assert donation.status == Donation.Status.SUCCEEDED
        assert donation.provider_payment_id == "5524759814"
        assert ledger.campaign_balances(campaign) == {"USD": 5000}

        resp = client.post(url, body, content_type="application/json", **np_headers(body))
        assert resp.json()["result"] == "duplicate"
        assert ledger.campaign_balances(campaign) == {"USD": 5000}

    def test_forged_ipn_rejected(self, client, crypto, donation_factory):
        donation = donation_factory(currency="USD", method="crypto", provider="nowpayments")
        body = json.dumps(np_payment(donation)).encode()
        resp = client.post(
            reverse("payment_webhook", args=["nowpayments"]), body, content_type="application/json",
            **np_headers(body, secret="devine"),
        )
        assert resp.status_code == 400
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING
        assert not WebhookEvent.objects.exists()

    @responses.activate
    def test_authentic_ipn_still_needs_server_confirmation(self, client, crypto, donation_factory):
        """L'IPN annonce « finished » mais l'API dit « confirming » : rien n'est compté."""
        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="nowpayments")
        responses.get(f"{NP_API}/payment/5524759814", json=np_payment(donation, payment_status="confirming"))
        body = json.dumps(np_payment(donation)).encode()
        client.post(reverse("payment_webhook", args=["nowpayments"]), body, content_type="application/json", **np_headers(body))
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING
        assert donation.provider_payment_id == "5524759814"  # mémorisé pour la réconciliation

    @responses.activate
    def test_payment_of_another_order_refused(self, crypto, donation_factory):
        donation = donation_factory(currency="USD", method="crypto", provider="nowpayments")
        responses.get(f"{NP_API}/payment/5524759814", json=np_payment(donation, order_id="AUTRE-DON"))
        with pytest.raises(ProviderError):
            get_provider("nowpayments").fetch_status(donation, {"payment_id": "5524759814"})

    @responses.activate
    def test_lower_price_blocked(self, crypto, donation_factory):
        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="nowpayments")
        responses.get(f"{NP_API}/payment/5524759814", json=np_payment(donation, price_amount=5))
        from apps.payments.services import refresh_donation

        refresh_donation(donation, {"payment_id": "5524759814"})
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING
        assert donation.needs_review

    @responses.activate
    def test_partial_payment_flagged_never_counted(self, crypto, donation_factory, campaign):
        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="nowpayments")
        responses.get(
            f"{NP_API}/payment/5524759814",
            json=np_payment(donation, payment_status="partially_paid", actually_paid=20),
        )
        from apps.payments.services import refresh_donation

        refresh_donation(donation, {"payment_id": "5524759814"})
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING
        assert donation.needs_review and "partiel" in donation.review_reason
        assert ledger.campaign_balances(campaign) == {}

    def test_no_payment_id_yet_means_pending_without_network(self, crypto, donation_factory):
        donation = donation_factory(currency="USD", method="crypto", provider="nowpayments")
        assert get_provider("nowpayments").fetch_status(donation, {}).status == "pending"

    def test_checkout_domain(self, crypto):
        provider = get_provider("nowpayments")
        assert provider.is_allowed_checkout_url("https://nowpayments.io/payment/?iid=1")
        assert not provider.is_allowed_checkout_url("https://nowpayments.io.attacker.example/payment")


# ---------------------------------------------------------------------------
# BTCPay Server
# ---------------------------------------------------------------------------
class TestBTCPay:
    def test_signature(self):
        body = b'{"type":"InvoiceSettled"}'
        sig = hmac.new(b"s", body, hashlib.sha256).hexdigest()
        verify_btcpay_signature(f"sha256={sig}", body, "s")
        with pytest.raises(InvalidWebhook):
            verify_btcpay_signature(f"sha256={sig}", b'{"type":"autre"}', "s")
        with pytest.raises(InvalidWebhook):
            verify_btcpay_signature(sig, body, "s")

    @responses.activate
    def test_invoice_creation(self, settings, campaign):
        settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": {}, "BTCPAY": BTC_CONF}
        responses.post(
            f"{BTC_API}/stores/STORE123/invoices",
            json={"id": "INV_1", "checkoutLink": BTC_CONF["URL"] + "/i/INV_1", "metadata": {}},
        )
        donation = create_donation(
            campaign=campaign, amount_minor=2500, currency="EUR", method="crypto",
            donor_email="diaspora@example.org",
        )
        assert donation.provider == "btcpay" and donation.provider_reference == "INV_1"
        sent = json.loads(responses.calls[0].request.body)
        assert sent["amount"] == "25.00" and sent["currency"] == "EUR"
        assert sent["metadata"]["orderId"] == donation.reference
        assert responses.calls[0].request.headers["Authorization"] == "token btc-key"

    @responses.activate
    def test_webhook_end_to_end(self, client, crypto, donation_factory, campaign):
        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="btcpay", provider_reference="INV_1")
        responses.get(f"{BTC_API}/invoices/INV_1", json=btc_invoice(donation))
        body = json.dumps({
            "deliveryId": "D1", "type": "InvoiceSettled", "storeId": "STORE123",
            "invoiceId": "INV_1", "metadata": {"orderId": donation.reference},
        }).encode()
        resp = client.post(reverse("payment_webhook", args=["btcpay"]), body, content_type="application/json", **btc_headers(body))
        assert resp.status_code == 200
        donation.refresh_from_db()
        assert donation.status == Donation.Status.SUCCEEDED
        assert ledger.campaign_balances(campaign) == {"USD": 5000}

    def test_forged_webhook_rejected(self, client, crypto, donation_factory):
        donation = donation_factory(currency="USD", method="crypto", provider="btcpay", provider_reference="INV_1")
        body = json.dumps({"deliveryId": "D2", "type": "InvoiceSettled", "invoiceId": "INV_1"}).encode()
        resp = client.post(
            reverse("payment_webhook", args=["btcpay"]), body, content_type="application/json",
            **btc_headers(body, secret="devine"),
        )
        assert resp.status_code == 400
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING

    @responses.activate
    def test_invoice_of_another_store_refused(self, crypto, donation_factory):
        donation = donation_factory(currency="USD", method="crypto", provider="btcpay", provider_reference="INV_1")
        responses.get(f"{BTC_API}/invoices/INV_1", json=btc_invoice(donation, storeId="AUTRE"))
        with pytest.raises(ProviderError):
            get_provider("btcpay").fetch_status(donation)

    @responses.activate
    @pytest.mark.parametrize(
        "status,extra,expected,flagged",
        [
            ("Processing", "None", Donation.Status.PENDING, False),
            ("Settled", "PaidOver", Donation.Status.SUCCEEDED, True),
            ("Settled", "Marked", Donation.Status.SUCCEEDED, True),
            ("Expired", "PaidPartial", Donation.Status.EXPIRED, True),
            ("Expired", "None", Donation.Status.EXPIRED, False),
            ("Invalid", "None", Donation.Status.FAILED, False),
        ],
    )
    def test_status_mapping(self, crypto, donation_factory, status, extra, expected, flagged):
        from apps.payments.services import refresh_donation

        donation = donation_factory(amount_minor=5000, currency="USD", method="crypto", provider="btcpay", provider_reference="INV_1")
        responses.get(f"{BTC_API}/invoices/INV_1", json=btc_invoice(donation, status=status, additionalStatus=extra))
        refresh_donation(donation)
        donation.refresh_from_db()
        assert donation.status == expected
        assert donation.needs_review is flagged

    def test_checkout_limited_to_own_server(self, crypto):
        provider = get_provider("btcpay")
        assert provider.is_allowed_checkout_url("https://btcpay.association.example/i/INV_1")
        assert not provider.is_allowed_checkout_url("https://evil.example/i/INV_1")


# ---------------------------------------------------------------------------
# Interface et configuration
# ---------------------------------------------------------------------------
def test_status_page_explains_blockchain_delay(client, crypto, donation_factory):
    donation = donation_factory(currency="USD", method="crypto", provider="nowpayments")
    resp = client.get(reverse("donation_status", args=[donation.pk]))
    assert "blockchain" in resp.content.decode()


def test_home_mentions_crypto_only_when_available(client, settings, campaign):
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": {}, "BTCPAY": {}}
    assert "Passerelle crypto" not in client.get("/").content.decode()
    settings.PAYMENTS = {**settings.PAYMENTS, "NOWPAYMENTS": NP_CONF}
    assert "Passerelle crypto" in client.get("/").content.decode()


def test_nowpayments_without_ipn_secret_blocks_production(settings):
    settings.DEBUG = False
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "NOWPAYMENTS": {**NP_CONF, "IPN_SECRET": ""}}
    ids = {issue.id for issue in run_checks()}
    assert "collecte.E004" in ids


def test_btcpay_requires_https_in_production(settings):
    settings.DEBUG = False
    settings.PAYMENTS = {**settings.PAYMENTS, "SANDBOX_ENABLED": False, "BTCPAY": {**BTC_CONF, "URL": "http://btcpay.local"}}
    ids = {issue.id for issue in run_checks()}
    assert "collecte.E005" in ids
