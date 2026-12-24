from django.db import models

from .immutable import ImmutableModel


class AuditLog(ImmutableModel):
    """Journal d'audit append-only des actions sensibles."""

    class Level(models.TextChoices):
        INFO = "info", "Information"
        WARNING = "warning", "Avertissement"
        CRITICAL = "critical", "Critique"

    created_at = models.DateTimeField("date", auto_now_add=True, db_index=True)
    action = models.CharField("action", max_length=64, db_index=True)
    level = models.CharField("niveau", max_length=16, choices=Level.choices, default=Level.INFO)
    # Pas de clé étrangère : l'audit doit survivre à toute suppression et ne
    # jamais être modifié par une cascade.
    actor_id = models.BigIntegerField("id acteur", null=True, blank=True, db_index=True)
    actor_email = models.CharField("acteur", max_length=254, blank=True)
    target_type = models.CharField("type de cible", max_length=64, blank=True)
    target_id = models.CharField("id cible", max_length=64, blank=True, db_index=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    user_agent = models.CharField("navigateur", max_length=255, blank=True)
    data = models.JSONField("détails", default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "entrée d'audit"
        verbose_name_plural = "journal d'audit"

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.actor_email or '-'}"
