import secrets
import uuid
from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.crypto import decrypt_str, encrypt_str
from apps.core.immutable import ImmutableModel
from apps.core.money import validate_currency_code, validate_iso_code

METHOD_CHOICES = [
    ("card", "Carte bancaire"),
    ("paypal", "PayPal"),
    ("mobile_money", "Mobile Money"),
    ("wave", "Wave"),
    ("crypto", "Cryptomonnaies"),
    ("bank_transfer", "Virement bancaire"),
]

PROVIDER_CHOICES = [
    ("stripe", "Stripe"),
    ("paypal", "PayPal"),
    ("flutterwave", "Flutterwave"),
    ("cinetpay", "CinetPay"),
    ("wave", "Wave"),
    ("nowpayments", "NOWPayments"),
    ("btcpay", "BTCPay Server"),
    ("bank_transfer", "Virement bancaire"),
    ("sandbox", "Bac à sable"),
]

_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sans 0/O/1/I : lisible au téléphone


def new_reference() -> str:
    """Référence transmise aux fournisseurs : alphanumérique, 20 caractères, imprévisible."""
    return "CF" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(18))


class Donation(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Créé"
        PENDING = "pending", "En attente de paiement"
        SUCCEEDED = "succeeded", "Payé"
        FAILED = "failed", "Échoué"
        CANCELLED = "cancelled", "Annulé"
        EXPIRED = "expired", "Expiré"
        REFUNDED = "refunded", "Remboursé"

    # Transitions autorisées. Un fournisseur peut confirmer tardivement un
    # paiement d'abord vu comme échoué/expiré (fréquent en Mobile Money),
    # mais un don payé ne redevient jamais « échoué » : seul le
    # remboursement est possible.
    TRANSITIONS = {
        Status.CREATED: {Status.PENDING, Status.FAILED, Status.CANCELLED, Status.EXPIRED},
        Status.PENDING: {Status.SUCCEEDED, Status.FAILED, Status.CANCELLED, Status.EXPIRED},
        Status.FAILED: {Status.SUCCEEDED},
        Status.CANCELLED: {Status.SUCCEEDED},
        Status.EXPIRED: {Status.SUCCEEDED},
        Status.SUCCEEDED: {Status.REFUNDED},
        Status.REFUNDED: set(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField("référence", max_length=32, unique=True, default=new_reference, editable=False)
    campaign = models.ForeignKey("campaigns.Campaign", on_delete=models.PROTECT, related_name="donations")
    amount_minor = models.BigIntegerField("montant (unités mineures)")
    currency = models.CharField("devise", max_length=3, validators=[validate_currency_code])
    method = models.CharField("moyen", max_length=16, choices=METHOD_CHOICES)
    provider = models.CharField("fournisseur", max_length=16, choices=PROVIDER_CHOICES)
    provider_reference = models.CharField("réf. session fournisseur", max_length=128, blank=True, db_index=True)
    provider_payment_id = models.CharField("réf. paiement fournisseur", max_length=128, blank=True, db_index=True)
    checkout_url = models.URLField("URL de paiement", max_length=2000, blank=True)
    status = models.CharField("statut", max_length=16, choices=Status.choices, default=Status.CREATED, db_index=True)

    donor_name = models.CharField("nom du donateur", max_length=120, blank=True)
    donor_email = models.EmailField("e-mail du donateur")
    is_anonymous = models.BooleanField("don anonyme", default=False)
    hide_amount = models.BooleanField("montant masqué au public", default=False)
    donor_country = models.CharField("pays du donateur (ISO)", max_length=2, blank=True)
    in_honor_of = models.CharField("don au nom de", max_length=120, blank=True)
    message = models.CharField("message", max_length=280, blank=True)
    donor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="donations"
    )
    client_ip = models.GenericIPAddressField(null=True, blank=True)

    needs_review = models.BooleanField("à contrôler", default=False, db_index=True)
    review_reason = models.CharField("motif du contrôle", max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    receipt_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "don"
        verbose_name_plural = "dons"
        indexes = [models.Index(fields=["campaign", "status"]), models.Index(fields=["provider", "provider_reference"])]
        constraints = [models.CheckConstraint(condition=models.Q(amount_minor__gt=0), name="donation_amount_positive")]

    def __str__(self) -> str:
        return f"Don {self.reference} ({self.get_status_display()})"

    @property
    def public_name(self) -> str:
        return "Anonyme" if self.is_anonymous or not self.donor_name else self.donor_name

    @property
    def is_final(self) -> bool:
        return self.status in (self.Status.SUCCEEDED, self.Status.REFUNDED)

    def can_transition_to(self, status: str) -> bool:
        return status in self.TRANSITIONS.get(self.status, set())


class WebhookEvent(models.Model):
    """Notification reçue d'un fournisseur. L'unicité (fournisseur, id) garantit un traitement unique."""

    provider = models.CharField(max_length=16, choices=PROVIDER_CHOICES)
    event_id = models.CharField(max_length=255)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    payload = models.JSONField(default=dict)
    donation = models.ForeignKey(Donation, on_delete=models.SET_NULL, null=True, blank=True, related_name="webhooks")
    processed_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=64, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-received_at"]
        verbose_name = "webhook reçu"
        verbose_name_plural = "webhooks reçus"
        constraints = [models.UniqueConstraint(fields=["provider", "event_id"], name="webhook_unique_event")]

    def __str__(self) -> str:
        return f"{self.provider}:{self.event_id}"


class LedgerTransaction(ImmutableModel):
    """Écriture comptable : un ensemble de lignes dont la somme est nulle par devise."""

    class Kind(models.TextChoices):
        DONATION = "donation", "Don encaissé"
        REFUND = "refund", "Remboursement"
        PAYOUT = "payout", "Retrait vers un compte de l'association"
        ADJUSTMENT = "adjustment", "Régularisation"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField("clé d'idempotence", max_length=128, unique=True)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    description = models.CharField(max_length=255)
    donation = models.ForeignKey(Donation, on_delete=models.PROTECT, null=True, blank=True, related_name="ledger_transactions")
    payout = models.ForeignKey("Payout", on_delete=models.PROTECT, null=True, blank=True, related_name="ledger_transactions")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "écriture comptable"
        verbose_name_plural = "grand livre — écritures"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} — {self.description}"


class LedgerEntry(ImmutableModel):
    """Ligne d'écriture. Convention : débit > 0, crédit < 0."""

    transaction = models.ForeignKey(LedgerTransaction, on_delete=models.PROTECT, related_name="entries")
    account = models.CharField("compte", max_length=64, db_index=True)
    currency = models.CharField(max_length=3, validators=[validate_currency_code])
    amount = models.BigIntegerField("montant signé (unités mineures)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ligne d'écriture"
        verbose_name_plural = "grand livre — lignes"
        indexes = [models.Index(fields=["account", "currency"])]
        constraints = [models.CheckConstraint(condition=~models.Q(amount=0), name="ledger_entry_non_zero")]

    def __str__(self) -> str:
        return f"{self.account} {self.amount} {self.currency}"


class Payout(models.Model):
    """Retrait des fonds collectés vers un compte de l'association (validation à quatre yeux)."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Demandé"
        APPROVED = "approved", "Approuvé"
        PAID = "paid", "Versé"
        REJECTED = "rejected", "Refusé"
        CANCELLED = "cancelled", "Annulé"

    class Method(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        WAVE = "wave", "Wave"
        BANK = "bank", "Virement bancaire"
        PAYPAL = "paypal", "PayPal"
        CRYPTO = "crypto", "Portefeuille crypto"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey("campaigns.Campaign", on_delete=models.PROTECT, related_name="payouts")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payouts_requested")
    amount_minor = models.BigIntegerField("montant (unités mineures)")
    currency = models.CharField(max_length=3, validators=[validate_currency_code])
    method = models.CharField("vers", max_length=16, choices=Method.choices)
    destination_encrypted = models.TextField(editable=False)
    destination_hint = models.CharField("destination (masquée)", max_length=40, editable=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)
    external_reference = models.CharField("référence du virement", max_length=128, blank=True)
    rejection_reason = models.CharField("motif de refus", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "retrait"
        verbose_name_plural = "retraits"
        constraints = [models.CheckConstraint(condition=models.Q(amount_minor__gt=0), name="payout_amount_positive")]

    def __str__(self) -> str:
        return f"Retrait {self.campaign} {self.amount_minor} {self.currency} ({self.get_status_display()})"

    def set_destination(self, value: str) -> None:
        value = value.strip()
        self.destination_encrypted = encrypt_str(value)
        self.destination_hint = "•••• " + value[-4:] if len(value) > 4 else "••••"

    @property
    def destination(self) -> str:
        return decrypt_str(self.destination_encrypted)


class ExchangeRate(models.Model):
    """Taux indicatifs (progression, convertisseur). N'affecte jamais la comptabilité."""

    base = models.CharField(max_length=3, validators=[validate_iso_code])
    quote = models.CharField(max_length=3, validators=[validate_iso_code])
    rate = models.DecimalField("1 base = rate quote", max_digits=20, decimal_places=8)
    is_fixed = models.BooleanField("parité fixe", default=False)
    source = models.CharField(max_length=40, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "taux de change indicatif"
        verbose_name_plural = "taux de change indicatifs"
        constraints = [models.UniqueConstraint(fields=["base", "quote"], name="exchange_rate_unique_pair")]

    def __str__(self) -> str:
        return f"1 {self.base} = {self.rate} {self.quote}"

    @classmethod
    def convert(cls, minor: int, from_code: str, to_code: str) -> int | None:
        from .rates import convert

        return convert(minor, from_code, to_code)


@receiver(post_save, sender=ExchangeRate)
@receiver(post_delete, sender=ExchangeRate)
def _rates_changed(**kwargs):
    from .rates import invalidate

    invalidate()
