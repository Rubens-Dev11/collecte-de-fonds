"""Met à jour les taux de change indicatifs (à lancer une fois par jour)."""

from django.core.management.base import BaseCommand, CommandError

from apps.payments.rates import RatesError, update_from_source


class Command(BaseCommand):
    help = "Télécharge les taux de change (base EUR) et met à jour les taux indicatifs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force", action="store_true", help="Accepter même une variation supérieure au seuil EXCHANGE_RATES_MAX_CHANGE."
        )

    def handle(self, *args, force=False, **options):
        try:
            summary = update_from_source(force=force)
        except RatesError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(f"Taux : {summary['created']} ajouté(s), {summary['updated']} mis à jour.")
        )
        if summary["rejected"]:
            self.stdout.write(
                self.style.WARNING("Variation trop forte, taux conservés : " + ", ".join(summary["rejected"]))
            )
