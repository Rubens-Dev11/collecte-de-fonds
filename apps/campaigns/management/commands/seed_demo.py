"""Crée des projets de démonstration (développement uniquement)."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.campaigns.models import Campaign

DEMO = [
    {
        "title": "Cagnotte générale 2027",
        "summary": "Objectif 5 millions de francs CFA pour financer toutes nos actions de l'année : formations, matériel, "
                   "hackathons et accompagnement des jeunes porteurs de projets tech.",
        "category": Campaign.Category.GENERAL,
        "goal_minor": 5_000_000,
        "is_featured": True,
        "ends_in_days": 190,
    },
    {
        "title": "Équiper un laboratoire informatique pour 60 lycéens",
        "summary": "Vingt ordinateurs, un serveur local et une connexion stable pour apprendre à coder dès le lycée.",
        "category": Campaign.Category.EQUIPMENT,
        "goal_minor": 7_500_000,
    },
    {
        "title": "Bootcamp développement web pour 30 jeunes femmes",
        "summary": "Douze semaines de formation intensive, mentorat et stage en entreprise à la clé.",
        "category": Campaign.Category.EDUCATION,
        "goal_minor": 4_500_000,
    },
    {
        "title": "Hackathon IA et agriculture 2027",
        "summary": "48 heures pour imaginer des outils numériques au service des agriculteurs, avec des prix pour les meilleures équipes.",
        "category": Campaign.Category.EVENTS,
        "goal_minor": 3_000_000,
    },
]


# Contributions fictives passées par le bac à sable (développement uniquement).
DEMO_CONTRIBUTIONS = [
    ("Awa N.", "CA", "CAD", 10000, "card", "Fière de ce que vous faites pour les jeunes !", False, False, ""),
    ("Jean-Paul M.", "FR", "EUR", 5000, "paypal", "", False, False, ""),
    ("", "US", "USD", 20000, "card", "Pour le labo informatique.", True, False, ""),
    ("Christelle T.", "CM", "XAF", 25000, "mobile_money", "Courage à toute l'équipe", False, False, ""),
    ("Famille Ndongo", "BE", "EUR", 15000, "card", "", False, True, "notre père, ingénieur"),
    ("Moussa D.", "SN", "XOF", 30000, "mobile_money", "", False, False, ""),
    ("Hervé K.", "DE", "EUR", 3000, "card", "Bravo pour le hackathon", False, False, ""),
    ("Linda E.", "CA", "CAD", 7500, "paypal", "", False, False, ""),
    ("Samuel B.", "CM", "XAF", 10000, "mobile_money", "", False, False, ""),
    ("Grace O.", "GB", "GBP", 4000, "card", "From London with love", False, False, ""),
]


class Command(BaseCommand):
    help = "Ajoute des projets de démonstration (refusé hors DEBUG). --contributions : remplit le registre."

    def add_arguments(self, parser):
        parser.add_argument("--contributions", action="store_true", help="Ajoute des contributions de démonstration.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo est réservé au développement (DEBUG=True).")
        owner = User.objects.filter(is_superuser=True).order_by("pk").first()
        if owner is None:
            owner, created = User.objects.get_or_create(
                email="equipe.demo@example.org", defaults={"first_name": "Équipe", "last_name": "Démo"}
            )
            if created:
                owner.set_unusable_password()  # compte de démonstration sans connexion possible
                owner.save()
        for data in DEMO:
            data = dict(data)
            ends_in = data.pop("ends_in_days", None)
            if ends_in:
                data["ends_at"] = timezone.now() + timedelta(days=ends_in)
            if Campaign.objects.filter(title=data["title"]).exists():
                continue
            if data.get("is_featured"):
                Campaign.objects.filter(is_featured=True).update(is_featured=False)
            Campaign.objects.create(
                owner=owner,
                description=data["summary"] + "\n\nProjet de démonstration : les paiements passent par le bac à sable.",
                beneficiary_name=settings.ORGANIZATION_NAME,
                country=settings.ORGANIZATION_COUNTRY,
                currency=settings.HOME_CURRENCY,
                status=Campaign.Status.ACTIVE,
                published_at=timezone.now(),
                **data,
            )
        self.stdout.write(self.style.SUCCESS(f"{Campaign.objects.count()} projet(s) en base."))
        if options["contributions"]:
            self._contributions()

    def _contributions(self):
        from apps.payments.models import Donation
        from apps.payments.providers import VerifiedPayment
        from apps.payments.services import apply_verified_status, create_donation

        if not settings.PAYMENTS["SANDBOX_ENABLED"]:
            raise CommandError("Activez PAYMENTS_SANDBOX_ENABLED pour créer des contributions de démonstration.")
        campaign = Campaign.objects.filter(is_featured=True, status=Campaign.Status.ACTIVE).first()
        if campaign is None:
            raise CommandError("Aucune cagnotte générale active.")
        created = 0
        for name, country, currency, minor, method, message, anonymous, hide, honor in DEMO_CONTRIBUTIONS:
            email = f"demo.{country.lower()}.{minor}@example.org"
            if Donation.objects.filter(campaign=campaign, donor_email=email).exists():
                continue
            donation = create_donation(
                campaign=campaign, amount_minor=minor, currency=currency, method=method, donor_email=email,
                donor_name=name, is_anonymous=anonymous or not name, message=message, donor_country=country,
                hide_amount=hide, in_honor_of=honor,
            )
            apply_verified_status(donation.pk, VerifiedPayment(
                status=Donation.Status.SUCCEEDED, amount_minor=minor, currency=currency,
                provider_payment_id=f"demo-{donation.reference}", raw_status="demo",
            ))
            created += 1
        self.stdout.write(self.style.SUCCESS(f"{created} contribution(s) de démonstration ajoutée(s) à « {campaign.title} »."))

