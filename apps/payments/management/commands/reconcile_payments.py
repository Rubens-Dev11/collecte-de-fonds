from django.core.management.base import BaseCommand

from apps.payments import ledger
from apps.payments.services import reconcile_pending


class Command(BaseCommand):
    help = (
        "Relit auprès des fournisseurs le statut des dons en attente (filet de sécurité si un webhook "
        "s'est perdu) et contrôle l'intégrité du grand livre. À planifier toutes les 5 minutes (cron)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="Ancienneté maximale des dons à relire.")
        parser.add_argument("--check-ledger", action="store_true", help="Vérifie l'équilibre du grand livre.")

    def handle(self, *args, **opts):
        stats = reconcile_pending(max_age_days=opts["days"])
        self.stdout.write(f"Dons relus : {stats}")
        if opts["check_ledger"]:
            problems = ledger.verify_integrity()
            if problems:
                for p in problems:
                    self.stderr.write(self.style.ERROR(p))
                raise SystemExit(1)
            self.stdout.write(self.style.SUCCESS("Grand livre équilibré."))
