"""Parcours de don complet via le fournisseur fictif, et règles de sécurité associées."""

from decimal import Decimal

import pytest
from django.core import mail
from django.urls import reverse

from apps.core.models import AuditLog
from apps.payments import ledger
from apps.payments.models import Donation, LedgerTransaction
from apps.payments.providers import VerifiedPayment
from apps.payments.providers.sandbox import set_outcome
from apps.payments.services import apply_verified_status

pytestmark = pytest.mark.django_db


def donate(client, campaign, **overrides):
    data = {
        "amount": "5000",
        "currency": "XAF",
        "method": "mobile_money",
        "donor_email": "donateur@example.org",
        "donor_name": "Awa Ndiaye",
        "message": "Courage !",
    }
    data.update(overrides)
    return client.post(reverse("donate", args=[campaign.slug]), data)


def test_full_successful_flow(client, campaign, django_capture_on_commit_callbacks):
    resp = donate(client, campaign)
    assert resp.status_code == 302
    donation = Donation.objects.get()
    assert donation.status == Donation.Status.PENDING
    assert donation.provider == "sandbox"
    assert resp["Location"] == reverse("checkout_redirect", args=[donation.pk])

    # La page intermédiaire ne redirige que vers l'URL du fournisseur enregistrée.
    page = client.get(resp["Location"])
    assert donation.checkout_url in page.content.decode()

    # Le donateur « paie » sur la page du fournisseur.
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("sandbox_checkout", args=[donation.reference]), {"outcome": "succeeded"}, follow=True)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.SUCCEEDED
    assert donation.paid_at is not None

    # Comptabilisé exactement une fois, au bon compte.
    assert LedgerTransaction.objects.filter(donation=donation).count() == 1
    assert ledger.campaign_balances(campaign) == {"XAF": 5000}
    assert ledger.verify_integrity() == []

    # Reçu envoyé.
    assert len(mail.outbox) == 1
    assert donation.reference in mail.outbox[0].body

    # Rejouer la vérification ne double rien.
    client.get(reverse("donation_return", args=[donation.pk]))
    assert LedgerTransaction.objects.filter(donation=donation).count() == 1
    assert ledger.campaign_balances(campaign) == {"XAF": 5000}


def test_failed_payment_not_counted(client, campaign):
    donate(client, campaign)
    donation = Donation.objects.get()
    client.post(reverse("sandbox_checkout", args=[donation.reference]), {"outcome": "failed"}, follow=True)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.FAILED
    assert ledger.campaign_balances(campaign) == {}


def test_tampered_amount_is_blocked(client, campaign):
    """Le fournisseur confirme un montant différent : rien n'est crédité, alerte critique."""
    donate(client, campaign)
    donation = Donation.objects.get()
    client.post(reverse("sandbox_checkout", args=[donation.reference]), {"outcome": "tampered"}, follow=True)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING
    assert donation.needs_review is True
    assert ledger.campaign_balances(campaign) == {}
    assert AuditLog.objects.filter(action="donation.amount_mismatch", level="critical").exists()


def test_currency_mismatch_is_blocked(donation_factory):
    donation = donation_factory()
    apply_verified_status(donation.pk, VerifiedPayment("succeeded", 5000, "XOF"))
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING
    assert donation.needs_review


def test_late_success_after_failure_is_accepted(donation_factory):
    """Mobile Money : un paiement vu « échoué » peut être confirmé ensuite par le fournisseur."""
    donation = donation_factory(status=Donation.Status.FAILED)
    apply_verified_status(donation.pk, VerifiedPayment("succeeded", 5000, "XAF"))
    donation.refresh_from_db()
    assert donation.status == Donation.Status.SUCCEEDED


def test_paid_donation_never_becomes_failed(donation_factory):
    donation = donation_factory()
    apply_verified_status(donation.pk, VerifiedPayment("succeeded", 5000, "XAF"))
    apply_verified_status(donation.pk, VerifiedPayment("failed"))
    donation.refresh_from_db()
    assert donation.status == Donation.Status.SUCCEEDED
    assert AuditLog.objects.filter(action="donation.transition_refused").exists()


def test_refund_reverses_ledger(donation_factory, campaign):
    donation = donation_factory()
    apply_verified_status(donation.pk, VerifiedPayment("succeeded", 5000, "XAF"))
    apply_verified_status(donation.pk, VerifiedPayment("refunded", 5000, "XAF"))
    donation.refresh_from_db()
    assert donation.status == Donation.Status.REFUNDED
    assert ledger.campaign_balances(campaign) == {}
    assert ledger.verify_integrity() == []


def test_platform_fee(settings, donation_factory, campaign):
    settings.PAYMENTS = {**settings.PAYMENTS, "PLATFORM_FEE_BPS": 300}  # 3 %
    donation = donation_factory(amount_minor=10000)
    apply_verified_status(donation.pk, VerifiedPayment("succeeded", 10000, "XAF"))
    assert ledger.campaign_balances(campaign) == {"XAF": 9700}
    assert ledger.balance(ledger.FEES_ACCOUNT, "XAF") == -300


def test_return_query_params_cannot_fake_success(client, donation_factory):
    """Ajouter ?status=successful à l'URL de retour ne change rien : seul le fournisseur fait foi."""
    donation = donation_factory()
    client.get(reverse("donation_return", args=[donation.pk]) + "?status=successful&transaction_id=123")
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING


class TestDonationForm:
    def test_amount_below_minimum(self, client, campaign):
        resp = donate(client, campaign, amount="50")
        assert resp.status_code == 400
        assert not Donation.objects.exists()

    def test_paypal_not_offered_in_cfa(self, client, campaign):
        resp = donate(client, campaign, method="paypal")
        assert resp.status_code == 400
        assert "pas disponible" in resp.content.decode()

    def test_paypal_ok_in_euros(self, client, campaign):
        resp = donate(client, campaign, method="paypal", currency="EUR", amount="20")
        assert resp.status_code == 302
        assert Donation.objects.get().amount_minor == 2000

    def test_honeypot_blocks_bots(self, client, campaign):
        resp = donate(client, campaign, site_web="http://spam.example")
        assert resp.status_code == 400
        assert not Donation.objects.exists()

    def test_inactive_campaign_refuses(self, client, campaign):
        campaign.status = campaign.Status.PAUSED
        campaign.save()
        resp = donate(client, campaign)
        assert resp.status_code == 400
        assert not Donation.objects.exists()

    def test_csrf_enforced(self, campaign):
        from django.test import Client

        resp = donate(Client(enforce_csrf_checks=True), campaign)
        assert resp.status_code == 403

    def test_rate_limited(self, client, campaign):
        codes = [donate(client, campaign).status_code for _ in range(10)]
        assert 429 in codes


def test_checkout_url_outside_provider_domain_is_refused(monkeypatch, campaign):
    from apps.payments.providers import CheckoutSession
    from apps.payments.providers.sandbox import SandboxProvider
    from apps.payments.services import DonationError, create_donation

    monkeypatch.setattr(
        SandboxProvider, "create_checkout", lambda self, d, u: CheckoutSession("https://evil.example/pay", "x")
    )
    with pytest.raises(DonationError):
        create_donation(campaign=campaign, amount_minor=5000, currency="XAF", method="mobile_money", donor_email="a@b.org")
    donation = Donation.objects.get()
    assert donation.status == Donation.Status.FAILED
    assert donation.needs_review
    assert AuditLog.objects.filter(action="donation.checkout_url_rejected", level="critical").exists()


def test_status_page_shows_minimal_data(client, donation_factory):
    donation = donation_factory(donor_email="secret@example.org")
    set_outcome(donation.reference, "pending")
    resp = client.get(reverse("donation_status", args=[donation.pk]))
    assert resp.status_code == 200
    assert "secret@example.org" not in resp.content.decode()


# ---------------------------------------------------------------------------
# Diaspora : devise suggérée selon le pays du donateur
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "headers,expected",
    [
        ({"HTTP_ACCEPT_LANGUAGE": "fr-CA,fr;q=0.9"}, "CAD"),
        ({"HTTP_ACCEPT_LANGUAGE": "en-US,en;q=0.8"}, "USD"),
        ({"HTTP_ACCEPT_LANGUAGE": "fr-FR"}, "EUR"),
        ({"HTTP_CF_IPCOUNTRY": "GB", "HTTP_ACCEPT_LANGUAGE": "fr-FR"}, "GBP"),
        ({"HTTP_ACCEPT_LANGUAGE": "fr"}, "XAF"),  # pays inconnu : devise du projet
        ({"HTTP_ACCEPT_LANGUAGE": "fr-SN"}, "XOF"),
    ],
)
def test_currency_suggested_from_donor_country(client, campaign, headers, expected):
    resp = client.get(campaign.get_absolute_url(), **headers)
    assert resp.context["form"]["currency"].value() == expected
    assert "Accept-Language" in resp["Vary"]


def test_donation_in_canadian_dollars(client, campaign):
    resp = donate(client, campaign, amount="50", currency="CAD", method="card")
    assert resp.status_code == 302
    donation = Donation.objects.get()
    assert (donation.amount_minor, donation.currency) == (5000, "CAD")


def test_detail_page_exposes_rates_for_equivalent(client, campaign):
    resp = client.get(campaign.get_absolute_url())
    config = resp.context["donation_config"]
    assert config["reference"] == "XAF"
    assert Decimal(config["rates"]["XOF"]) == Decimal("655.957")
    assert "CAD" in config["methods"] and "card" in config["methods"]["CAD"]
