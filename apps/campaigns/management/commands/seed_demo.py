"""Crée des projets de démonstration (développement uniquement)."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.campaigns.models import Campaign

DEMO = [
    {
        "title": "Soutenir l'association",
        "summary": "Un don libre qui finance l'ensemble de nos actions : formations, matériel, événements et fonctionnement.",
        "category": Campaign.Category.GENERAL,
        "goal_minor": 10_000_000,
        "is_featured": True,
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


class Command(BaseCommand):
    help = "Ajoute des projets de démonstration (refusé hors DEBUG)."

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
            if Campaign.objects.filter(title=data["title"]).exists():
                continue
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
