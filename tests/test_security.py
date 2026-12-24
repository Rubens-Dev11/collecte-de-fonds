"""En-têtes, authentification, accès de l'équipe, chiffrement et retraits à quatre yeux."""

import io

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django.urls import reverse
from PIL import Image

from apps.accounts.models import User
from apps.campaigns.models import Campaign
from apps.core.crypto import decrypt_str, encrypt_str
from apps.core.models import AuditLog
from apps.core.net import client_ip
from apps.payments import ledger
from apps.payments.models import Payout
from apps.payments.providers import VerifiedPayment
from apps.payments.services import (
    PayoutError,
    approve_payout,
    available_for_payout,
    mark_payout_paid,
    request_payout,
    apply_verified_status,
)

from .conftest import make_user

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# En-têtes HTTP
# ---------------------------------------------------------------------------
def test_security_headers(client):
    resp = client.get("/")
    csp = resp["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert "unsafe-inline" not in csp
    assert resp["X-Frame-Options"] == "DENY"
    assert resp["X-Content-Type-Options"] == "nosniff"
    assert resp["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in resp["Permissions-Policy"]
    assert resp["Cross-Origin-Opener-Policy"] == "same-origin"


def test_hsts_and_secure_cookies_in_production_settings():
    assert settings.SECURE_HSTS_SECONDS >= 31536000
    assert settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE
    assert settings.SESSION_COOKIE_HTTPONLY
    assert settings.SESSION_COOKIE_NAME.startswith("__Host-")
    assert settings.PASSWORD_HASHERS[0].endswith("MD5PasswordHasher")  # tests uniquement


def test_authenticated_pages_not_cached(client, owner):
    client.force_login(owner)
    resp = client.get(reverse("dashboard"))
    assert "no-store" in resp["Cache-Control"]


# ---------------------------------------------------------------------------
# Authentification et administration
# ---------------------------------------------------------------------------
def test_admin_login_goes_through_allauth(client):
    resp = client.get(reverse("admin:login"))
    assert resp.status_code == 302
    assert resp["Location"].startswith(reverse("account_login"))


def test_staff_without_mfa_is_forced_to_enable_it(client):
    staff = make_user("nouvel.admin@example.org", staff=True, superuser=True, mfa=False)
    client.force_login(staff)
    resp = client.get(reverse("admin:index"))
    assert resp.status_code == 302
    assert resp["Location"] == reverse("mfa_activate_totp")


def test_staff_with_mfa_reaches_admin(client, staff_a):
    client.force_login(staff_a)
    assert client.get(reverse("admin:index")).status_code == 200


def test_failed_login_is_audited(client, owner):
    client.post(reverse("account_login"), {"login": owner.email, "password": "mauvais"})
    assert AuditLog.objects.filter(action="auth.login_failed").exists()


def test_public_signup_is_closed(client):
    """Seule l'équipe a un compte : impossible de s'inscrire depuis le site."""
    strong = "Un-mot-de-passe-tres-solide-2027"
    resp = client.post(reverse("account_signup"), {"email": "x@example.org", "password1": strong, "password2": strong})
    assert resp.status_code == 200
    assert "fermées" in resp.content.decode() or "closed" in resp.content.decode().lower()
    assert not User.objects.filter(email="x@example.org").exists()


def test_password_policy_rejects_weak_password(client, settings):
    settings.ACCOUNT_ALLOW_SIGNUPS = True
    resp = client.post(
        reverse("account_signup"), {"email": "x@example.org", "password1": "12345678", "password2": "12345678"}
    )
    assert resp.status_code == 200
    assert not User.objects.filter(email="x@example.org").exists()


# ---------------------------------------------------------------------------
# IP derrière proxy
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "count,xff,remote,expected",
    [
        (0, "1.2.3.4", "10.0.0.1", "10.0.0.1"),  # sans proxy : XFF ignoré (forgeable)
        (1, "6.6.6.6, 41.202.1.9", "10.0.0.1", "41.202.1.9"),  # entrée la plus à droite
        (1, "pas-une-ip", "10.0.0.1", "10.0.0.1"),
    ],
)
def test_client_ip(count, xff, remote, expected):
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=xff, REMOTE_ADDR=remote)
    with override_settings(TRUSTED_PROXY_COUNT=count):
        assert client_ip(request) == expected


# ---------------------------------------------------------------------------
# Chiffrement
# ---------------------------------------------------------------------------
def test_encryption_roundtrip_and_tamper_detection():
    token = encrypt_str("+237690000000")
    assert "690000000" not in token
    assert decrypt_str(token) == "+237690000000"
    with pytest.raises(ValueError):
        decrypt_str(token[:-4] + "AAAA")


# ---------------------------------------------------------------------------
# Versements
# ---------------------------------------------------------------------------
@pytest.fixture
def funded(campaign, donation_factory):
    d = donation_factory(amount_minor=100_000)
    apply_verified_status(d.pk, VerifiedPayment("succeeded", 100_000, "XAF"))
    return campaign


def _request(campaign, owner, amount=60_000):
    return request_payout(
        campaign=campaign, user=owner, amount_minor=amount, currency="XAF", method="mobile_money", destination="+237690001122"
    )


def test_payout_four_eyes(funded, owner, staff_a, staff_b):
    payout = _request(funded, owner)
    assert payout.destination_hint == "•••• 1122"
    assert "690001122" not in payout.destination_encrypted
    assert payout.destination == "+237690001122"

    approve_payout(payout, staff_a)
    with pytest.raises(PayoutError):
        mark_payout_paid(payout, staff_a, "OM-123")  # celui qui approuve ne confirme pas
    mark_payout_paid(payout, staff_b, "OM-123")
    payout.refresh_from_db()
    assert payout.status == Payout.Status.PAID
    assert ledger.campaign_balances(funded) == {"XAF": 40_000}
    assert ledger.verify_integrity() == []


def test_payout_cannot_exceed_balance(funded, owner):
    _request(funded, owner, 60_000)
    assert available_for_payout(funded, "XAF") == 40_000
    with pytest.raises(PayoutError):
        _request(funded, owner, 50_000)  # le montant réservé est déduit


def test_payout_requires_team_member_with_mfa(funded):
    outsider = make_user("donateur.curieux@example.org", mfa=True)
    with pytest.raises(PayoutError, match="équipe"):
        _request(funded, outsider)
    member = make_user("membre@example.org", staff=True, superuser=True, mfa=False)
    with pytest.raises(PayoutError, match="double authentification"):
        _request(funded, member)


def test_requester_cannot_approve_own_payout(funded, owner):
    payout = _request(funded, owner)
    with pytest.raises(PayoutError, match="quatre yeux"):
        approve_payout(payout, owner)


def test_non_staff_cannot_approve(funded, owner):
    payout = _request(funded, owner)
    other = make_user("intrus@example.org")
    with pytest.raises(PayoutError):
        approve_payout(payout, other)


def test_single_manager_mode_is_explicit_and_audited(funded, owner, settings):
    settings.PAYMENTS = {**settings.PAYMENTS, "PAYOUT_FOUR_EYES": False}
    payout = _request(funded, owner)
    approve_payout(payout, owner)
    mark_payout_paid(payout, owner, "VIR-001")
    payout.refresh_from_db()
    assert payout.status == Payout.Status.PAID
    assert AuditLog.objects.get(action="payout.paid").data["four_eyes"] is False


def test_payout_view_reserved_to_team(client, funded):
    intruder = make_user("autre@example.org", mfa=True)
    client.force_login(intruder)
    assert client.get(reverse("payout_request", args=[funded.pk])).status_code == 403


# ---------------------------------------------------------------------------
# Projets
# ---------------------------------------------------------------------------
def test_draft_project_not_public(client, campaign, owner):
    campaign.status = campaign.Status.DRAFT
    campaign.save()
    assert client.get(campaign.get_absolute_url()).status_code == 404
    client.force_login(owner)
    assert client.get(campaign.get_absolute_url()).status_code == 200  # aperçu pour l'équipe


def test_only_team_creates_projects(client):
    url = reverse("campaign_create")
    assert client.get(url).status_code == 302  # anonyme : connexion
    client.force_login(make_user("donateur@example.org"))
    assert client.get(url).status_code == 403


def test_publish_pause_close(client, campaign, owner):
    campaign.status = Campaign.Status.DRAFT
    campaign.save()
    url = lambda action: reverse("campaign_set_status", args=[campaign.slug, action])  # noqa: E731

    client.force_login(make_user("visiteur@example.org"))
    assert client.post(url("publish")).status_code == 403

    client.force_login(owner)
    client.post(url("publish"))
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.ACTIVE and campaign.published_at
    client.post(url("pause"))
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.PAUSED and not campaign.is_accepting_donations
    client.post(url("close"))
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.CLOSED
    client.post(url("publish"))  # un projet terminé ne revient pas en ligne
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.CLOSED
    assert client.get(url("publish")).status_code == 405
    assert AuditLog.objects.filter(action="campaign.close").exists()


def test_donate_button_targets_featured_project(client, campaign, owner):
    other = Campaign.objects.create(
        owner=owner, title="Fonds général", summary="s", description="d", beneficiary_name="Asso",
        currency="XAF", goal_minor=1000, status=Campaign.Status.ACTIVE, is_featured=True,
    )
    resp = client.get(reverse("donate_shortcut"))
    assert resp["Location"] == other.get_absolute_url() + "#don-titre"


def test_cover_image_is_reencoded(client, owner, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    client.force_login(owner)
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1200), "green").save(buf, format="PNG")
    resp = client.post(
        reverse("campaign_create"),
        {
            "title": "Nouveau projet", "summary": "Résumé", "description": "Texte", "category": "equipment",
            "beneficiary_name": "Association", "country": "cm", "currency": "XAF", "goal": "500000",
            "is_featured": "on",
            "cover": SimpleUploadedFile("photo.png", buf.getvalue(), content_type="image/png"),
        },
    )
    assert resp.status_code == 302
    c = Campaign.objects.get(title="Nouveau projet")
    assert c.status == Campaign.Status.DRAFT  # brouillon tant qu'il n'est pas publié
    assert c.is_featured
    assert c.country == "CM"
    assert c.cover.name.endswith(".jpg")
    with Image.open(c.cover.path) as img:
        assert img.width == 1600  # redimensionnée, métadonnées supprimées


def test_team_pages_render(client, funded, owner):
    from apps.payments.models import Donation

    Donation.objects.filter(campaign=funded).update(needs_review=True)
    client.force_login(owner)
    resp = client.get(reverse("dashboard"))
    assert resp.status_code == 200
    body = resp.content.decode()
    assert "Espace association" in body and "à contrôler" in body
    assert "100\u202f000\u202fFCFA" in body  # fonds collectés
    for name, args in (("campaign_create", []), ("campaign_edit", [funded.slug]), ("payout_request", [funded.pk])):
        assert client.get(reverse(name, args=args)).status_code == 200
    resp = client.get(funded.get_absolute_url())
    assert "Mettre en pause" in resp.content.decode()


def test_dashboard_refused_to_non_team(client):
    client.force_login(make_user("curieux@example.org"))
    assert client.get(reverse("dashboard")).status_code == 403


def test_favicon_redirect(client):
    resp = client.get("/favicon.ico")
    assert resp.status_code == 301 and resp["Location"].endswith("favicon.svg")
