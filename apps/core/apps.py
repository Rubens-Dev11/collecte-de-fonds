from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Sécurité et audit"

    def ready(self) -> None:
        from . import checks, signals  # noqa: F401  (enregistrement)
