"""Crée la cagnotte générale de l'association (aucune donnée fictive : zéro don au départ).

Exemple :
    python manage.py init_cagnotte --titre "Cagnotte générale 2027" --objectif 5000000 --fin 2027-12-31
"""

from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.campaigns.models import Campaign
from apps.core.money import MoneyError, to_minor

DEFAULT_SUMMARY = (
    "La cagnotte qui finance l'ensemble des actions de l'association : formations, matériel, "
    "événements et accompagnement des porteurs de projets tech."
)


class Command(BaseCommand):
    help = "Crée (ou met à jour) la cagnotte générale mise en avant sur l'accueil. Ne crée aucun don."

    def add_arguments(self, parser):
        parser.add_argument("--titre", default="Cagnotte générale")
        parser.add_argument("--objectif", default="5000000", help="Objectif dans la devise du site (HOME_CURRENCY).")
        parser.add_argument("--fin", default="", help="Date de fin AAAA-MM-JJ (facultatif).")
        parser.add_argument("--resume", default=DEFAULT_SUMMARY)

    def handle(self, *args, **opts):
        currency = settings.HOME_CURRENCY
        try:
            goal_minor = to_minor(Decimal(opts["objectif"].replace(" ", "").replace(",", ".")), currency)
        except (InvalidOperation, ValueError, MoneyError) as exc:
            raise CommandError("Objectif invalide : indiquez un nombre, par exemple 5000000.") from exc
        if goal_minor <= 0:
            raise CommandError("L'objectif doit être positif.")
        ends_at = None
        if opts["fin"]:
            try:
                day = datetime.strptime(opts["fin"], "%Y-%m-%d").date()
            except ValueError as exc:
                raise CommandError("Date de fin invalide : format AAAA-MM-JJ.") from exc
            ends_at = timezone.make_aware(datetime.combine(day, time(23, 59)))

        owner = User.objects.filter(is_superuser=True).order_by("pk").first()
        if owner is None:
            # Compte technique, propriétaire des cagnottes tant que l'équipe n'a pas de compte.
            # Il ne peut pas se connecter (mot de passe inutilisable, compte inactif).
            owner, created = User.objects.get_or_create(
                email="association@localhost", defaults={"first_name": settings.ORGANIZATION_NAME[:150], "is_active": False}
            )
            if created:
                owner.set_unusable_password()
                owner.save()

        campaign = Campaign.objects.filter(is_featured=True).first()
        fields = {
            "title": opts["titre"],
            "summary": opts["resume"],
            "goal_minor": goal_minor,
            "currency": currency,
            "ends_at": ends_at,
        }
        if campaign is None:
            campaign = Campaign.objects.create(
                owner=owner,
                description=opts["resume"],
                category=Campaign.Category.GENERAL,
                beneficiary_name=settings.ORGANIZATION_NAME,
                country=settings.ORGANIZATION_COUNTRY,
                status=Campaign.Status.ACTIVE,
                published_at=timezone.now(),
                is_featured=True,
                **fields,
            )
            self.stdout.write(self.style.SUCCESS(f"Cagnotte « {campaign.title} » créée et publiée."))
        else:
            for key, value in fields.items():
                setattr(campaign, key, value)
            campaign.save()
            self.stdout.write(self.style.SUCCESS(f"Cagnotte « {campaign.title} » mise à jour."))
