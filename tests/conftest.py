import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import User
from apps.campaigns.models import Campaign


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def make_user(email, *, staff=False, superuser=False, mfa=False, password="Un-mot-de-passe-solide-42"):
    user = User.objects.create_user(email=email, password=password, is_staff=staff, is_superuser=superuser)
    EmailAddress.objects.create(user=user, email=email, verified=True, primary=True)
    if mfa:
        Authenticator.objects.create(user=user, type=Authenticator.Type.TOTP, data={"secret": "x"})
    return user


@pytest.fixture
def owner(db):
    """Membre de l'équipe de l'association (crée les projets, enregistre les retraits)."""
    return make_user("tresorier@example.org", staff=True, superuser=True, mfa=True)


@pytest.fixture
def staff_a(db):
    return make_user("admin.a@example.org", staff=True, superuser=True, mfa=True)


@pytest.fixture
def staff_b(db):
    return make_user("admin.b@example.org", staff=True, superuser=True, mfa=True)


@pytest.fixture
def campaign(owner):
    return Campaign.objects.create(
        owner=owner,
        title="Laboratoire informatique",
        summary="Des ordinateurs pour le lycée.",
        description="Description détaillée.",
        beneficiary_name="Association Tech",
        country="CM",
        currency="XAF",
        goal_minor=1_000_000,
        status=Campaign.Status.ACTIVE,
        published_at=timezone.now(),
    )


@pytest.fixture
def donation_factory(campaign):
    from apps.payments.models import Donation

    def make(**kwargs):
        defaults = dict(
            campaign=campaign,
            amount_minor=5000,
            currency="XAF",
            method="mobile_money",
            provider="sandbox",
            donor_email="donateur@example.org",
            status=Donation.Status.PENDING,
        )
        defaults.update(kwargs)
        return Donation.objects.create(**defaults)

    return make
