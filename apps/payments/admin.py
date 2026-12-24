from django.contrib import admin, messages

from apps.core.admin_mixins import ReadOnlyAdmin
from apps.core.audit import log_event
from apps.core.money import format_money

from .models import Donation, ExchangeRate, LedgerEntry, LedgerTransaction, Payout, WebhookEvent
from .services import PayoutError, approve_payout, mark_payout_paid, refresh_donation, reject_payout


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ("reference", "campaign", "amount", "method", "provider", "status", "needs_review", "created_at")
    list_filter = ("status", "needs_review", "provider", "method", "currency")
    search_fields = ("reference", "donor_email", "provider_reference", "provider_payment_id", "campaign__title")
    date_hierarchy = "created_at"
    actions = ["reverify", "mark_reviewed"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields if f.name != "review_reason"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Montant")
    def amount(self, obj):
        return format_money(obj.amount_minor, obj.currency)

    @admin.action(description="Revérifier auprès du fournisseur")
    def reverify(self, request, queryset):
        for donation in queryset:
            refresh_donation(donation)
        log_event("admin.donations_reverified", request=request, count=queryset.count())
        self.message_user(request, "Statuts relus auprès des fournisseurs.", messages.SUCCESS)

    @admin.action(description="Marquer comme contrôlé")
    def mark_reviewed(self, request, queryset):
        for donation in queryset.filter(needs_review=True):
            donation.needs_review = False
            donation.save(update_fields=["needs_review", "updated_at"])
            log_event("donation.reviewed", request=request, target=donation, level="warning", reason=donation.review_reason)
        self.message_user(request, "Dons marqués comme contrôlés.", messages.SUCCESS)


@admin.register(WebhookEvent)
class WebhookEventAdmin(ReadOnlyAdmin):
    list_display = ("received_at", "provider", "event_id", "result", "processed_at", "donation")
    list_filter = ("provider", "result")
    search_fields = ("event_id",)


class LedgerEntryInline(admin.TabularInline):
    model = LedgerEntry
    extra = 0
    can_delete = False
    readonly_fields = ("account", "currency", "amount", "created_at")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(LedgerTransaction)
class LedgerTransactionAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "kind", "description", "key")
    list_filter = ("kind",)
    search_fields = ("key", "description")
    inlines = [LedgerEntryInline]


@admin.register(LedgerEntry)
class LedgerEntryAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "account", "currency", "amount", "transaction")
    list_filter = ("currency",)
    search_fields = ("account",)


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ("created_at", "campaign", "amount", "method", "destination_hint", "status", "requested_by", "approved_by")
    list_filter = ("status", "method", "currency")
    search_fields = ("campaign__title", "requested_by__email", "external_reference")
    actions = ["approve", "reject", "mark_paid"]

    def get_readonly_fields(self, request, obj=None):
        editable = {"external_reference", "rejection_reason"}
        fields = [f.name for f in self.model._meta.fields if f.name not in editable]
        return fields + ["destination_full"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Montant")
    def amount(self, obj):
        return format_money(obj.amount_minor, obj.currency)

    @admin.display(description="Destination complète")
    def destination_full(self, obj):
        if obj is None or not obj.pk:
            return "—"
        try:
            return obj.destination
        except ValueError:
            return "Illisible (clé de chiffrement ?)"

    def change_view(self, request, object_id, form_url="", extra_context=None):
        # Toute consultation des coordonnées déchiffrées est tracée.
        log_event("payout.destination_viewed", request=request, level="warning", payout=object_id)
        return super().change_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        if change and form.changed_data:
            log_event("payout.edited", request=request, target=obj, level="warning", fields=form.changed_data)
        super().save_model(request, obj, form, change)

    def _run(self, request, queryset, fn, label):
        ok = 0
        for payout in queryset:
            try:
                fn(payout)
                ok += 1
            except PayoutError as exc:
                self.message_user(request, f"{payout} : {exc}", messages.ERROR)
        if ok:
            self.message_user(request, f"{ok} retrait(s) {label}.", messages.SUCCESS)

    @admin.action(description="Approuver (1re validation)")
    def approve(self, request, queryset):
        self._run(request, queryset, lambda p: approve_payout(p, request.user, request), "approuvé(s)")

    @admin.action(description="Refuser (motif requis dans la fiche)")
    def reject(self, request, queryset):
        def do(p):
            if not p.rejection_reason:
                raise PayoutError("renseignez d'abord le motif de refus dans la fiche.")
            reject_payout(p, request.user, p.rejection_reason, request)

        self._run(request, queryset, do, "refusé(s)")

    @admin.action(description="Marquer comme versé (référence requise dans la fiche)")
    def mark_paid(self, request, queryset):
        self._run(
            request, queryset, lambda p: mark_payout_paid(p, request.user, p.external_reference, request), "marqué(s) comme versé(s)"
        )


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ("base", "quote", "rate", "is_fixed", "source", "updated_at")
    list_filter = ("is_fixed", "base")
    search_fields = ("quote",)

    def get_readonly_fields(self, request, obj=None):
        return ("base", "quote", "rate", "is_fixed") if obj and obj.is_fixed else ("is_fixed",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        log_event("fx.updated", request=request, target=obj, rate=str(obj.rate))
