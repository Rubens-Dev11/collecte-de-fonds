"""Aucune simulation sur le site : seuls de vrais prestataires sont proposés."""

from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.campaigns.models import Campaign
from apps.payments.models import Donation
from apps.payments.providers import providers_in_test_mode

pytestmark = pytest.mark.django_db

NO_PROVIDER = {
    "SANDBOX_ENABLED": False,
    "STRIPE": {}, "PAYPAL": {}, "FLUTTERWAVE": {}, "CINETPAY": {}, "WAVE": {},
    "NOWPAYMENTS": {}, "BTCPAY": {}, "BANK_TRANSFER": {"ACCOUNTS": [], "EXPIRY_DAYS": 21},
}


def test_sandbox_cannot_be_enabled_by_environment():
    """Le fournisseur fictif n'est lu dans aucune variable d'environnement du site."""
    settings_py = (Path(__file__).resolve().parent.parent / "config" / "settings.py").read_text(encoding="utf-8")
    assert '"SANDBOX_ENABLED": False,' in settings_py
    assert "PAYMENTS_SANDBOX_ENABLED" not in settings_py


def test_without_real_provider_the_form_is_replaced_by_an_honest_notice(client, campaign, settings):
    settings.PAYMENTS = {**settings.PAYMENTS, **NO_PROVIDER}
    page = client.get(campaign.get_absolute_url()).content.decode()
    assert "Les paiements ouvrent bientôt" in page
    assert 'id="donation-form"' not in page
    assert "data-pick-method" not in page
    response = client.post(reverse("donate", args=[campaign.slug]), {
        "amount": "50", "currency": "EUR", "method": "card", "donor_email": "a@example.org", "donor_country": "FR",
    })
    assert not Donation.objects.exists()
    assert response.status_code in (200, 400)


def test_only_connected_methods_are_offered(client, campaign, settings):
    settings.PAYMENTS = {**settings.PAYMENTS, **NO_PROVIDER, "FLUTTERWAVE": {"SECRET_KEY": "FLWSECK_TEST-x", "WEBHOOK_HASH": "h"}}
    page = client.get(campaign.get_absolute_url()).content.decode()
    assert 'data-pick-method="card"' in page and 'data-pick-method="mobile_money"' in page
    assert 'data-pick-method="paypal"' not in page and 'data-pick-method="bank_transfer"' not in page


def test_test_mode_banner_follows_real_provider_keys(client, campaign, settings):
    settings.PAYMENTS = {**settings.PAYMENTS, **NO_PROVIDER, "FLUTTERWAVE": {"SECRET_KEY": "FLWSECK_TEST-abc"}}
    assert providers_in_test_mode()
    assert "Aucune somme n'est débitée" in client.get(campaign.get_absolute_url()).content.decode()

    settings.PAYMENTS = {**settings.PAYMENTS, "FLUTTERWAVE": {"SECRET_KEY": "FLWSECK-live-abc"}}
    assert not providers_in_test_mode()
    assert "Aucune somme n'est débitée" not in client.get(campaign.get_absolute_url()).content.decode()


def test_init_cagnotte_creates_real_featured_campaign_without_donations(owner):
    call_command("init_cagnotte", "--titre", "Cagnotte générale 2027", "--objectif", "5 000 000", "--fin", "2027-12-31")
    campaign = Campaign.objects.get(is_featured=True)
    assert campaign.title == "Cagnotte générale 2027"
    assert campaign.goal_minor == 5_000_000 and campaign.currency == "XAF"
    assert campaign.status == Campaign.Status.ACTIVE and campaign.ends_at.date().isoformat() == "2027-12-31"
    assert not Donation.objects.exists()

    call_command("init_cagnotte", "--titre", "Cagnotte 2027", "--objectif", "6000000")
    assert Campaign.objects.filter(is_featured=True).count() == 1
    assert Campaign.objects.get(is_featured=True).goal_minor == 6_000_000


def test_init_cagnotte_refuses_bad_input(owner):
    with pytest.raises(CommandError):
        call_command("init_cagnotte", "--objectif", "beaucoup")
    with pytest.raises(CommandError):
        call_command("init_cagnotte", "--fin", "31/12/2027")
