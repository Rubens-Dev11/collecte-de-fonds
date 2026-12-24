from django.core.management.base import BaseCommand

from apps.core.crypto import generate_key


class Command(BaseCommand):
    help = "Génère une clé Fernet pour FIELD_ENCRYPTION_KEYS (à garder secrète)."

    def handle(self, *args, **options):
        self.stdout.write(generate_key())
