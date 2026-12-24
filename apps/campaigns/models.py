import secrets

from django.conf import settings
from django.db import models
from django.db.models import Count, Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from apps.core.money import validate_currency_code


class Campaign(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        ACTIVE = "active", "En ligne"
        PAUSED = "paused", "En pause"
        CLOSED = "closed", "Terminé"

    class Category(models.TextChoices):
        GENERAL = "general", "Soutien à l'association"
        EDUCATION = "education", "Formation au numérique"
        INNOVATION = "innovation", "Innovation et recherche"
        STARTUP = "startup", "Entrepreneuriat tech"
        EQUIPMENT = "equipment", "Équipement et infrastructures"
        OPEN_SOURCE = "open_source", "Logiciel libre"
        INCLUSION = "inclusion", "Inclusion numérique"
        EVENTS = "events", "Événements et hackathons"
        OTHER = "other", "Autre"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="campaigns")
    title = models.CharField("titre", max_length=120)
    slug = models.SlugField(max_length=140, unique=True, editable=False)
    summary = models.CharField("résumé", max_length=240)
    description = models.TextField("description", max_length=10000)
    cover = models.ImageField("image de couverture", upload_to="campaigns/%Y/%m/", blank=True)
    category = models.CharField("catégorie", max_length=16, choices=Category.choices, default=Category.INNOVATION)
    beneficiary_name = models.CharField("porté par", max_length=150)
    country = models.CharField("pays (ISO)", max_length=2, default="CM")
    currency = models.CharField("devise de l'objectif", max_length=3, validators=[validate_currency_code], default="XAF")
    goal_minor = models.BigIntegerField("objectif (unités mineures)")
    ends_at = models.DateTimeField("date de fin", null=True, blank=True)
    status = models.CharField("statut", max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    is_featured = models.BooleanField(
        "mis en avant", default=False, help_text="Affiché en premier, cible du bouton « Faire un don »."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_featured", "-published_at", "-created_at"]
        verbose_name = "projet"
        verbose_name_plural = "projets"
        constraints = [models.CheckConstraint(condition=models.Q(goal_minor__gt=0), name="campaign_goal_positive")]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:110] or "projet"
            self.slug = f"{base}-{secrets.token_hex(3)}"
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("campaign_detail", args=[self.slug])

    # --- règles métier -----------------------------------------------------
    @property
    def is_accepting_donations(self) -> bool:
        if self.status != self.Status.ACTIVE:
            return False
        return self.ends_at is None or self.ends_at > timezone.now()

    @property
    def is_public(self) -> bool:
        return self.status in (self.Status.ACTIVE, self.Status.CLOSED, self.Status.PAUSED)

    @property
    def is_editable(self) -> bool:
        return self.status != self.Status.CLOSED

    def has_donations(self) -> bool:
        return self.donations.filter(status="succeeded").exists()

    # --- montants collectés -----------------------------------------------
    def raised_by_currency(self) -> dict[str, int]:
        rows = (
            self.donations.filter(status="succeeded")
            .values("currency")
            .annotate(total=Sum("amount_minor"))
            .order_by()
        )
        return {r["currency"]: r["total"] for r in rows}

    def donors_count(self) -> int:
        return self.donations.filter(status="succeeded").aggregate(n=Count("id"))["n"]

    def progress(self) -> dict:
        """Total estimé dans la devise du projet (taux de conversion indicatifs)."""
        from apps.payments.rates import convert

        by_currency = self.raised_by_currency()
        total, unconverted = 0, {}
        for code, minor in by_currency.items():
            converted = convert(minor, code, self.currency)
            if converted is None:
                unconverted[code] = minor
            else:
                total += converted
        percent = min(100, int(total * 100 / self.goal_minor)) if self.goal_minor else 0
        return {
            "total_minor": total,
            "percent": percent,
            "by_currency": by_currency,
            "unconverted": unconverted,
            "is_estimate": any(code != self.currency for code in by_currency),
        }
