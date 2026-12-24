from datetime import datetime, time, timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.utils import timezone

from apps.core.money import CURRENCY_CHOICES, MoneyError, from_minor, get_currency, to_minor
from apps.core.uploads import sanitize_public_image

from .models import Campaign


class CampaignForm(forms.ModelForm):
    goal = forms.DecimalField(label="Objectif", min_value=Decimal("1"), max_digits=14, decimal_places=2)
    currency = forms.ChoiceField(label="Devise de l'objectif", choices=CURRENCY_CHOICES)
    ends_on = forms.DateField(
        label="Date de fin (facultatif)", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )

    class Meta:
        model = Campaign
        fields = [
            "title", "summary", "description", "category", "beneficiary_name", "country", "currency", "cover", "is_featured",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 10}),
            "summary": forms.TextInput(attrs={"maxlength": 240}),
        }
        help_texts = {
            "summary": "Une phrase qui donne envie de soutenir (240 caractères).",
            "beneficiary_name": "L'association, ou l'équipe qui mène ce projet en son sein.",
            "cover": "JPG, PNG ou WebP, 5 Mo maximum. L'image est recadrée et ses métadonnées supprimées.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        if not inst.pk:
            self.initial.setdefault("beneficiary_name", settings.ORGANIZATION_NAME)
            self.initial.setdefault("country", settings.ORGANIZATION_COUNTRY)
            self.initial.setdefault("currency", settings.HOME_CURRENCY)
        if inst.pk:
            self.initial.setdefault("goal", from_minor(inst.goal_minor, inst.currency))
            if inst.ends_at:
                self.initial.setdefault("ends_on", timezone.localtime(inst.ends_at).date())
            if inst.has_donations():
                # La devise ne change plus une fois des dons reçus.
                self.fields["currency"].disabled = True

    def clean_country(self):
        value = (self.cleaned_data.get("country") or "").strip().upper()
        if len(value) != 2 or not value.isalpha():
            raise forms.ValidationError("Code pays à deux lettres (ex. CM, SN, CI, FR).")
        return value

    def clean_ends_on(self):
        value = self.cleaned_data.get("ends_on")
        if value:
            today = timezone.localdate()
            if value <= today:
                raise forms.ValidationError("La date de fin doit être dans le futur.")
            if value > today + timedelta(days=730):
                raise forms.ValidationError("Un projet dure au maximum deux ans.")
        return value

    def clean_cover(self):
        cover = self.cleaned_data.get("cover")
        if cover and hasattr(cover, "content_type"):  # nouveau fichier envoyé
            return sanitize_public_image(cover)
        return cover

    def clean(self):
        data = super().clean()
        currency = data.get("currency") or self.instance.currency
        goal = data.get("goal")
        if goal is not None and currency:
            try:
                minor = to_minor(goal, currency)
            except MoneyError as exc:
                self.add_error("goal", str(exc))
            else:
                cur = get_currency(currency)
                if minor > cur.max_amount * 10**cur.exponent * 1000:
                    self.add_error("goal", "Objectif trop élevé.")
                data["goal_minor"] = minor
        return data

    def apply_featured(self, campaign) -> None:
        """Un seul projet mis en avant à la fois."""
        if campaign.is_featured:
            type(campaign).objects.exclude(pk=campaign.pk).filter(is_featured=True).update(is_featured=False)

    def save(self, commit=True):
        campaign = super().save(commit=False)
        campaign.goal_minor = self.cleaned_data["goal_minor"]
        ends_on = self.cleaned_data.get("ends_on")
        campaign.ends_at = timezone.make_aware(datetime.combine(ends_on, time(23, 59, 59))) if ends_on else None
        if commit:
            campaign.save()
        return campaign
