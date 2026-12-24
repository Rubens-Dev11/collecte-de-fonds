"""Cagnotte : virement bancaire, options du donateur, registre public, export, pages de parcours."""

import re

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditLog
from apps.payments import ledger
from apps.payments.models import Donation
from apps.payments.providers import VerifiedPayment
from apps.payments.services import BankTransferError, apply_verified_status, confirm_bank_transfer

from .conftest import make_user

pytestmark = pytest.mark.django_db

ACCOUNTS = [
    {"currency": "XAF", "holder": "Association Tech", "bank": "Banque de test", "account_number": "10005 00001 0123"},
    {"currency": "EUR", "holder": "Association Tech", "iban": "FR76 3000 6000 0112 3456 7890 189", "bic": "AGRIFRPP"},
]


@pytest.fixture
def bank(settings):
    settings.PAYMENTS = {**settings.PAYMENTS, "BANK_TRANSFER": {"ACCOUNTS": ACCOUNTS, "EXPIRY_DAYS": 21}}


def donate(client, campaign, **overrides):
    data = {
        "amount": "50",
        "currency": "EUR",
        "method": "bank_transfer",
        "donor_email": "diaspora@example.org",
        "donor_name": "Awa Ndiaye",
        "donor_country": "FR",
    }
    data.update(overrides)
    return client.post(reverse("donate", args=[campaign.slug]), data)


def succeed(donation):
    return apply_verified_status(donation.pk, VerifiedPayment(
        status=Donation.Status.SUCCEEDED, amount_minor=donation.amount_minor, currency=donation.currency,
    ))


# --- Virement bancaire ---------------------------------------------------------
def test_bank_transfer_is_hidden_without_accounts(client, campaign):
    resp = donate(client, campaign)
    assert resp.status_code == 400
    assert not Donation.objects.exists()


def test_bank_transfer_shows_instructions_and_emails_them(client, campaign, bank, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        resp = donate(client, campaign)
    donation = Donation.objects.get()
    assert donation.provider == "bank_transfer"
    assert donation.status == Donation.Status.PENDING
    assert donation.donor_country == "FR"
    assert resp["Location"] == reverse("bank_transfer_instructions", args=[donation.pk])

    page = client.get(resp["Location"]).content.decode()
    assert donation.reference in page
    assert "FR76 3000 6000 0112 3456 7890 189" in page
    assert "10005 00001 0123" not in page  # seul le compte de la devise choisie

    assert len(mail.outbox) == 1
    assert donation.reference in mail.outbox[0].body
    assert "FR76 3000 6000 0112 3456 7890 189" in mail.outbox[0].body
    # Le statut générique renvoie vers les instructions de virement.
    assert client.get(reverse("donation_status", args=[donation.pk]))["Location"] == resp["Location"]


def test_bank_transfer_stays_pending_until_team_confirms(campaign, bank, owner, donation_factory):
    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR", amount_minor=5000)
    from apps.payments.services import refresh_donation

    assert refresh_donation(donation).status == Donation.Status.PENDING
    confirmed = confirm_bank_transfer(donation, owner, amount_minor=5000, bank_reference="VIR-2027-0042")
    assert confirmed.status == Donation.Status.SUCCEEDED
    assert confirmed.provider_payment_id == "VIR-2027-0042"
    assert ledger.campaign_balances(campaign)["EUR"] > 0
    assert AuditLog.objects.filter(action="donation.bank_transfer_confirmed").exists()


def test_bank_transfer_records_amount_actually_received(campaign, bank, owner, donation_factory):
    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR", amount_minor=10000)
    confirmed = confirm_bank_transfer(donation, owner, amount_minor=9200, bank_reference="SWIFT-123")
    assert confirmed.status == Donation.Status.SUCCEEDED
    assert confirmed.amount_minor == 9200
    assert "annoncé" in confirmed.review_reason


def test_bank_transfer_confirmation_rules(campaign, bank, owner, donation_factory):
    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR")
    no_mfa = make_user("benevole@example.org", staff=True, superuser=True, mfa=False)
    with pytest.raises(BankTransferError):
        confirm_bank_transfer(donation, no_mfa, amount_minor=5000, bank_reference="X")
    with pytest.raises(BankTransferError):
        confirm_bank_transfer(donation, owner, amount_minor=5000, bank_reference="  ")
    card = donation_factory(method="card", provider="sandbox", currency="EUR")
    with pytest.raises(BankTransferError):
        confirm_bank_transfer(card, owner, amount_minor=5000, bank_reference="X")
    confirm_bank_transfer(donation, owner, amount_minor=5000, bank_reference="OK-1")
    with pytest.raises(BankTransferError):
        confirm_bank_transfer(Donation.objects.get(pk=donation.pk), owner, amount_minor=5000, bank_reference="OK-2")


def test_bank_transfer_confirm_view_requires_team(client, campaign, bank, owner, donation_factory):
    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR")
    url = reverse("bank_transfer_confirm", args=[donation.pk])
    client.force_login(make_user("curieux@example.org", mfa=True))
    assert client.post(url, {"amount": "50", "bank_reference": "X"}).status_code in (302, 403)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING

    client.force_login(owner)
    resp = client.post(url, {"amount": "50,00", "bank_reference": "VIR-9"})
    assert resp.status_code == 302
    donation.refresh_from_db()
    assert donation.status == Donation.Status.SUCCEEDED


def test_dashboard_lists_pending_transfers(client, campaign, bank, owner, donation_factory):
    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR")
    client.force_login(owner)
    assert donation.reference in client.get(reverse("dashboard")).content.decode()


# --- Options du donateur et registre public ----------------------------------------
def test_donor_options_are_saved(client, campaign):
    resp = donate(client, campaign, method="mobile_money", currency="XAF", amount="5000", donor_country="CM",
                  hide_amount="on", in_honor_of="Papa Joseph")
    assert resp.status_code == 302
    d = Donation.objects.get()
    assert (d.donor_country, d.hide_amount, d.in_honor_of) == ("CM", True, "Papa Joseph")


def test_unknown_country_is_refused(client, campaign):
    resp = donate(client, campaign, method="mobile_money", currency="XAF", amount="5000", donor_country="ZZ")
    assert resp.status_code == 400
    assert not Donation.objects.exists()


def test_register_respects_anonymity_and_hidden_amounts(client, campaign, donation_factory):
    succeed(donation_factory(donor_name="Awa Ndiaye", donor_country="CA", currency="XAF", amount_minor=25000))
    succeed(donation_factory(donor_name="Secret Person", is_anonymous=True, donor_country="FR", amount_minor=7000))
    succeed(donation_factory(donor_name="Paul Discret", hide_amount=True, donor_country="US", amount_minor=999000))
    donation_factory(donor_name="Pas Encore Payé", donor_country="CM")  # en attente : absent du registre

    page = client.get(campaign.get_absolute_url()).content.decode()
    assert "Awa Ndiaye" in page and "Canada" in page
    assert "Secret Person" not in page and "Anonyme" in page
    assert "Paul Discret" in page and "montant masqué" in page
    assert "9 990 FCFA" not in page.replace("\u202f", " ").replace("\xa0", " ")
    assert "Pas Encore Payé" not in page
    assert re.search(r"<strong>3</strong>\s*<span>pays donateurs", page)


def test_register_sort_and_country_filter(client, campaign, donation_factory):
    succeed(donation_factory(donor_name="Petit Don", donor_country="CM", amount_minor=1000, paid_at=timezone.now()))
    succeed(donation_factory(donor_name="Gros Don", donor_country="CA", amount_minor=90000))
    page = client.get(campaign.get_absolute_url() + "?tri=montant").content.decode()
    assert page.index("Gros Don") < page.index("Petit Don")
    page = client.get(campaign.get_absolute_url() + "?pays=CA").content.decode()
    register = page[page.index('id="registre"'):]
    assert "Gros Don" in register and "Petit Don" not in register


# --- Export (équipe) ---------------------------------------------------------------
def test_export_is_team_only_and_neutralises_formulas(client, campaign, owner, donation_factory):
    succeed(donation_factory(donor_name="=HYPERLINK(\"http://x\")", message="+cmd", donor_country="CM"))
    url = reverse("donations_export")
    assert client.get(url).status_code in (302, 403)
    client.force_login(owner)
    resp = client.get(url)
    assert resp.status_code == 200
    body = resp.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in body and "'+cmd" in body
    assert AuditLog.objects.filter(action="donations.exported").exists()


# --- Pages publiques -------------------------------------------------------------------
def test_how_to_give_page_shows_routes(client, campaign):
    page = client.get(reverse("how_to_give")).content.decode()
    for text in ("Amérique du Nord", "Europe", "Afrique centrale", "Carte bancaire", "Mobile Money"):
        assert text in page


def test_home_features_general_cagnotte_with_board(client, campaign):
    campaign.is_featured = True
    campaign.save()
    page = client.get("/").content.decode()
    assert campaign.title in page
    assert 'id="donation-form"' in page
    assert "Registre des contributions" in page
    assert "img/pay/visa.svg" in page


def test_reconcile_expires_old_bank_transfer(campaign, bank, donation_factory):
    """Un virement jamais reçu passe « expiré » à l'échéance, même au-delà de la fenêtre de 7 jours."""
    from datetime import timedelta

    from apps.payments.services import reconcile_pending

    donation = donation_factory(method="bank_transfer", provider="bank_transfer", currency="EUR", amount_minor=5000)
    Donation.objects.filter(pk=donation.pk).update(created_at=timezone.now() - timedelta(days=22))
    reconcile_pending(max_age_days=7)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.EXPIRED
