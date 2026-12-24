"""Webhooks signés et adaptateurs des fournisseurs (API simulées avec `responses`)."""

import hashlib
import hmac
import json
import time

import pytest
import requests
import responses
from django.urls import reverse

from apps.payments import ledger
from apps.payments.models import Donation, WebhookEvent
from apps.payments.providers import InvalidWebhook, ProviderError
from apps.payments.providers.cinetpay import CinetPayProvider
from apps.payments.providers.flutterwave import FlutterwaveProvider
from apps.payments.providers.paypal import PayPalProvider
from apps.payments.providers.wave import WaveProvider, verify_wave_signature

pytestmark = pytest.mark.django_db

WAVE_CONF = {"API_KEY": "wave_sn_prod_test", "WEBHOOK_SECRET": "wave_sn_WHS_test"}
FLW_CONF = {"SECRET_KEY": "FLWSECK_TEST-x", "WEBHOOK_HASH": "mon-hash-secret"}
CP_CONF = {"API_KEY": "cp-key", "SITE_ID": "105", "SECRET_KEY": "cp-secret", "VERIFY_HMAC": False}
PP_CONF = {"CLIENT_ID": "pp-id", "CLIENT_SECRET": "pp-secret", "WEBHOOK_ID": "WH-1", "MODE": "sandbox"}


@pytest.fixture
def providers(settings):
    settings.PAYMENTS = {
        **settings.PAYMENTS,
        "WAVE": WAVE_CONF,
        "FLUTTERWAVE": FLW_CONF,
        "CINETPAY": CP_CONF,
        "PAYPAL": PP_CONF,
    }


def wave_headers(body: bytes, secret=WAVE_CONF["WEBHOOK_SECRET"], ts=None):
    ts = str(int(ts or time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + body, hashlib.sha256).hexdigest()
    return {"HTTP_WAVE_SIGNATURE": f"t={ts},v1={sig}"}


# ---------------------------------------------------------------------------
# Wave
# ---------------------------------------------------------------------------
class TestWave:
    def test_signature_valid(self):
        body = b'{"id":"EV_1"}'
        ts = str(int(time.time()))
        sig = hmac.new(b"s", ts.encode() + body, hashlib.sha256).hexdigest()
        verify_wave_signature(f"t={ts},v1={sig}", body, "s")

    def test_signature_wrong_secret(self):
        body = b'{"id":"EV_1"}'
        ts = str(int(time.time()))
        sig = hmac.new(b"autre", ts.encode() + body, hashlib.sha256).hexdigest()
        with pytest.raises(InvalidWebhook):
            verify_wave_signature(f"t={ts},v1={sig}", body, "s")

    def test_signature_replay_rejected(self):
        body = b"{}"
        old = str(int(time.time()) - 3600)
        sig = hmac.new(b"s", old.encode() + body, hashlib.sha256).hexdigest()
        with pytest.raises(InvalidWebhook):
            verify_wave_signature(f"t={old},v1={sig}", body, "s")

    def test_body_tampering_detected(self):
        ts = str(int(time.time()))
        sig = hmac.new(b"s", ts.encode() + b'{"amount":"100"}', hashlib.sha256).hexdigest()
        with pytest.raises(InvalidWebhook):
            verify_wave_signature(f"t={ts},v1={sig}", b'{"amount":"999999"}', "s")

    @responses.activate
    def test_webhook_end_to_end_and_duplicate(self, client, providers, donation_factory, campaign):
        donation = donation_factory(currency="XOF", method="wave", provider="wave", provider_reference="cos-abc")
        responses.get(
            "https://api.wave.com/v1/checkout/sessions/cos-abc",
            json={
                "id": "cos-abc", "amount": "5000", "currency": "XOF", "client_reference": donation.reference,
                "checkout_status": "complete", "payment_status": "succeeded", "transaction_id": "T_1",
            },
        )
        body = json.dumps({
            "id": "EV_42", "type": "checkout.session.completed",
            "data": {"id": "cos-abc", "client_reference": donation.reference},
        }).encode()
        url = reverse("payment_webhook", args=["wave"])
        resp = client.post(url, body, content_type="application/json", **wave_headers(body))
        assert resp.status_code == 200
        donation.refresh_from_db()
        assert donation.status == Donation.Status.SUCCEEDED
        assert donation.provider_payment_id == "T_1"

        # Même événement rejoué : ignoré, aucun double comptage.
        resp = client.post(url, body, content_type="application/json", **wave_headers(body))
        assert resp.json()["result"] == "duplicate"
        assert WebhookEvent.objects.count() == 1
        assert ledger.campaign_balances(campaign) == {"XOF": 5000}

    def test_forged_webhook_rejected(self, client, providers, donation_factory):
        donation = donation_factory(currency="XOF", method="wave", provider="wave", provider_reference="cos-abc")
        body = json.dumps({"id": "EV_X", "data": {"id": "cos-abc", "client_reference": donation.reference}}).encode()
        resp = client.post(
            reverse("payment_webhook", args=["wave"]), body, content_type="application/json",
            **wave_headers(body, secret="secret-devine"),
        )
        assert resp.status_code == 400
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING
        assert not WebhookEvent.objects.exists()


# ---------------------------------------------------------------------------
# Flutterwave
# ---------------------------------------------------------------------------
class TestFlutterwave:
    @responses.activate
    def test_authentic_webhook_still_needs_server_confirmation(self, client, providers, donation_factory):
        """Webhook authentique annonçant un succès, mais l'API dit « pending » : on ne crédite pas."""
        donation = donation_factory(provider="flutterwave")
        responses.get(
            "https://api.flutterwave.com/v3/transactions/777/verify",
            json={"status": "success", "data": {"id": 777, "tx_ref": donation.reference, "status": "pending", "amount": 5000, "currency": "XAF"}},
        )
        body = json.dumps({"event": "charge.completed", "data": {"id": 777, "tx_ref": donation.reference, "status": "successful"}})
        resp = client.post(
            reverse("payment_webhook", args=["flutterwave"]), body, content_type="application/json",
            HTTP_VERIF_HASH=FLW_CONF["WEBHOOK_HASH"],
        )
        assert resp.status_code == 200
        donation.refresh_from_db()
        assert donation.status == Donation.Status.PENDING

    def test_wrong_hash_rejected(self, client, providers, donation_factory):
        donation_factory(provider="flutterwave")
        resp = client.post(
            reverse("payment_webhook", args=["flutterwave"]), "{}", content_type="application/json", HTTP_VERIF_HASH="mauvais"
        )
        assert resp.status_code == 400

    @responses.activate
    def test_transaction_of_another_donation_is_rejected(self, providers, donation_factory):
        """Un attaquant fournit l'identifiant d'une AUTRE transaction réussie du même montant."""
        donation = donation_factory(provider="flutterwave")
        responses.get(
            "https://api.flutterwave.com/v3/transactions/999/verify",
            json={"status": "success", "data": {"id": 999, "tx_ref": "CFAUTREREFERENCE0000", "status": "successful", "amount": 5000, "currency": "XAF"}},
        )
        with pytest.raises(ProviderError):
            FlutterwaveProvider(FLW_CONF).fetch_status(donation, {"transaction_id": "999"})

    @responses.activate
    def test_success_mapping(self, providers, donation_factory):
        donation = donation_factory(provider="flutterwave")
        responses.get(
            "https://api.flutterwave.com/v3/transactions/5/verify",
            json={"status": "success", "data": {"id": 5, "tx_ref": donation.reference, "status": "successful", "amount": 5000, "currency": "XAF"}},
        )
        result = FlutterwaveProvider(FLW_CONF).fetch_status(donation, {"transaction_id": "5"})
        assert (result.status, result.amount_minor, result.currency) == ("succeeded", 5000, "XAF")

    @responses.activate
    def test_checkout_creation(self, providers, donation_factory):
        from apps.payments.services import checkout_urls

        donation = donation_factory(provider="flutterwave")
        responses.post(
            "https://api.flutterwave.com/v3/payments",
            json={"status": "success", "data": {"link": "https://checkout.flutterwave.com/v3/hosted/pay/abc"}},
        )
        session = FlutterwaveProvider(FLW_CONF).create_checkout(donation, checkout_urls(donation))
        sent = json.loads(responses.calls[0].request.body)
        assert sent["tx_ref"] == donation.reference
        assert sent["amount"] == "5000"
        assert sent["payment_options"] == "mobilemoneyfranco"
        assert sent["redirect_url"].startswith("https://collecte.test/")
        assert FlutterwaveProvider(FLW_CONF).is_allowed_checkout_url(session.checkout_url)


# ---------------------------------------------------------------------------
# CinetPay
# ---------------------------------------------------------------------------
class TestCinetPay:
    @responses.activate
    def test_notification_triggers_server_check(self, client, providers, donation_factory, campaign):
        donation = donation_factory(provider="cinetpay")
        responses.post(
            "https://api-checkout.cinetpay.com/v2/payment/check",
            json={"code": "00", "message": "SUCCES", "data": {"amount": "5000", "currency": "XAF", "status": "ACCEPTED"}},
        )
        resp = client.post(
            reverse("payment_webhook", args=["cinetpay"]), {"cpm_site_id": "105", "cpm_trans_id": donation.reference}
        )
        assert resp.status_code == 200
        donation.refresh_from_db()
        assert donation.status == Donation.Status.SUCCEEDED
        assert ledger.campaign_balances(campaign) == {"XAF": 5000}

    def test_wrong_site_rejected(self, client, providers, donation_factory):
        donation = donation_factory(provider="cinetpay")
        resp = client.post(reverse("payment_webhook", args=["cinetpay"]), {"cpm_site_id": "666", "cpm_trans_id": donation.reference})
        assert resp.status_code == 400

    def test_availability_ping(self, client, providers):
        assert client.get(reverse("payment_webhook", args=["cinetpay"])).status_code == 200

    @responses.activate
    @pytest.mark.parametrize("raw,expected", [("REFUSED", "failed"), ("WAITING_FOR_CUSTOMER", "pending"), ("ACCEPTED", "succeeded")])
    def test_status_mapping(self, providers, donation_factory, raw, expected):
        donation = donation_factory(provider="cinetpay")
        responses.post(
            "https://api-checkout.cinetpay.com/v2/payment/check",
            json={"code": "00", "data": {"amount": "5000", "currency": "XAF", "status": raw}},
        )
        assert CinetPayProvider(CP_CONF).fetch_status(donation).status == expected

    @responses.activate
    def test_verification_outage_returns_503_for_retry(self, client, providers, donation_factory):
        donation = donation_factory(provider="cinetpay")
        responses.post("https://api-checkout.cinetpay.com/v2/payment/check", body=requests.exceptions.ConnectionError("down"))
        resp = client.post(reverse("payment_webhook", args=["cinetpay"]), {"cpm_site_id": "105", "cpm_trans_id": donation.reference})
        assert resp.status_code == 503
        assert WebhookEvent.objects.get().processed_at is None  # sera retraité


# ---------------------------------------------------------------------------
# PayPal
# ---------------------------------------------------------------------------
class TestPayPal:
    def _token(self):
        responses.post("https://api-m.sandbox.paypal.com/v1/oauth2/token", json={"access_token": "A21", "expires_in": 3600})

    @responses.activate
    def test_approved_order_is_captured(self, providers, donation_factory):
        donation = donation_factory(provider="paypal", method="paypal", currency="EUR", amount_minor=2500, provider_reference="ORDER1")
        self._token()
        responses.get(
            "https://api-m.sandbox.paypal.com/v2/checkout/orders/ORDER1",
            json={"id": "ORDER1", "status": "APPROVED", "purchase_units": [{"reference_id": donation.reference}]},
        )
        responses.post(
            "https://api-m.sandbox.paypal.com/v2/checkout/orders/ORDER1/capture",
            json={
                "id": "ORDER1", "status": "COMPLETED",
                "purchase_units": [{"payments": {"captures": [{"id": "CAP9", "status": "COMPLETED", "amount": {"currency_code": "EUR", "value": "25.00"}}]}}],
            },
        )
        result = PayPalProvider(PP_CONF).fetch_status(donation)
        assert (result.status, result.amount_minor, result.currency, result.provider_payment_id) == ("succeeded", 2500, "EUR", "CAP9")
        capture_call = responses.calls[-1].request
        assert capture_call.headers["PayPal-Request-Id"] == f"capture-{donation.reference}"  # capture idempotente

    @responses.activate
    def test_webhook_signature_refused(self, client, providers, donation_factory):
        donation_factory(provider="paypal", method="paypal", currency="EUR", amount_minor=2500, provider_reference="ORDER1")
        self._token()
        responses.post(
            "https://api-m.sandbox.paypal.com/v1/notifications/verify-webhook-signature",
            json={"verification_status": "FAILURE"},
        )
        resp = client.post(
            reverse("payment_webhook", args=["paypal"]),
            json.dumps({"id": "WH-EV", "event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "ORDER1"}}),
            content_type="application/json",
            HTTP_PAYPAL_AUTH_ALGO="SHA256withRSA",
            HTTP_PAYPAL_CERT_URL="https://api.paypal.com/cert.pem",
            HTTP_PAYPAL_TRANSMISSION_ID="t1",
            HTTP_PAYPAL_TRANSMISSION_SIG="sig",
            HTTP_PAYPAL_TRANSMISSION_TIME="2026-12-24T10:00:00Z",
        )
        assert resp.status_code == 400

    def test_cfa_not_supported(self):
        assert not PayPalProvider(PP_CONF).supports("paypal", "XAF")
        assert PayPalProvider(PP_CONF).supports("paypal", "EUR")


# ---------------------------------------------------------------------------
# Routage et domaines de redirection
# ---------------------------------------------------------------------------
def test_routing_prefers_real_provider(providers):
    from apps.payments.routing import pick_provider

    assert pick_provider("mobile_money", "XAF").name == "cinetpay"
    assert pick_provider("wave", "XOF").name == "wave"
    assert pick_provider("paypal", "EUR").name == "paypal"
    assert pick_provider("paypal", "XAF") is None


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://pay.wave.com/c/cos-1", True),
        ("https://wave.com.evil.example/c", False),
        ("http://pay.wave.com/c", False),
        ("https://evilwave.com/c", False),
    ],
)
def test_checkout_domain_allowlist(url, ok):
    assert WaveProvider(WAVE_CONF).is_allowed_checkout_url(url) is ok


def test_stripe_webhook_signature(settings, donation_factory, client):
    import stripe

    settings.PAYMENTS = {**settings.PAYMENTS, "STRIPE": {"SECRET_KEY": "sk_test_x", "WEBHOOK_SECRET": "whsec_test"}}
    payload = json.dumps({"id": "evt_1", "object": "event", "type": "checkout.session.completed", "data": {"object": {"id": "cs_1", "object": "checkout.session"}}})
    ts = int(time.time())
    sig = hmac.new(b"whsec_test", f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    url = reverse("payment_webhook", args=["stripe"])
    bad = client.post(url, payload, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={ts},v1={'0' * 64}")
    assert bad.status_code == 400
    good = client.post(url, payload, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={ts},v1={sig}")
    assert good.status_code == 200
    assert good.json()["result"] == "unknown_donation"
    assert stripe  # SDK bien installé
