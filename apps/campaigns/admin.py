from django.contrib import admin, messages
from django.utils import timezone

from apps.core.audit import log_event
from apps.core.money import format_money

from .models import Campaign


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "is_featured", "category", "goal", "created_at")
    list_filter = ("status", "is_featured", "category", "currency")
    search_fields = ("title", "slug", "summary")
    readonly_fields = ("owner", "slug", "created_at", "updated_at", "published_at", "status")
    actions = ["publish", "pause", "close"]

    @admin.display(description="Objectif")
    def goal(self, obj):
        return format_money(obj.goal_minor, obj.currency)

    def has_add_permission(self, request):
        return False  # création depuis l'espace association (contrôles et image nettoyée)

    def has_delete_permission(self, request, obj=None):
        return False  # un projet ayant pu recevoir des fonds n'est jamais supprimé

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.is_featured:
            Campaign.objects.exclude(pk=obj.pk).filter(is_featured=True).update(is_featured=False)
        if change and form.changed_data:
            log_event("admin.campaign_changed", request=request, target=obj, level="warning", fields=form.changed_data)

    def _set_status(self, request, queryset, status, allowed_from, action):
        changed = 0
        for campaign in queryset:
            if campaign.status not in allowed_from:
                continue
            previous = campaign.status
            campaign.status = status
            fields = ["status", "updated_at"]
            if status == Campaign.Status.ACTIVE and not campaign.published_at:
                campaign.published_at = timezone.now()
                fields.append("published_at")
            campaign.save(update_fields=fields)
            log_event(action, request=request, target=campaign, level="warning", previous=previous)
            changed += 1
        self.message_user(request, f"{changed} projet(s) mis à jour.", messages.SUCCESS if changed else messages.WARNING)

    @admin.action(description="Publier", permissions=["change"])
    def publish(self, request, queryset):
        S = Campaign.Status
        self._set_status(request, queryset, S.ACTIVE, {S.DRAFT, S.PAUSED}, "campaign.publish")

    @admin.action(description="Mettre en pause", permissions=["change"])
    def pause(self, request, queryset):
        S = Campaign.Status
        self._set_status(request, queryset, S.PAUSED, {S.ACTIVE}, "campaign.pause")

    @admin.action(description="Terminer", permissions=["change"])
    def close(self, request, queryset):
        S = Campaign.Status
        self._set_status(request, queryset, S.CLOSED, {S.ACTIVE, S.PAUSED}, "campaign.close")
