from decimal import Decimal

from django import forms

from apps.core.geo import COUNTRY_NAMES, country_choices, guess_country, suggest_currency
from apps.core.money import CURRENCIES, MoneyError, to_minor, validate_donation_amount

from .models import Payout
from .routing import METHODS, available_currencies, pick_provider


class DonationForm(forms.Form):
    amount = forms.DecimalField(label="Montant", min_value=Decimal("0.01"), max_digits=14, decimal_places=2, localize=True)
    currency = forms.ChoiceField(label="Devise")
    method = forms.ChoiceField(label="Moyen de paiement", choices=[(k, v["label"]) for k, v in METHODS.items()])
    donor_country = forms.ChoiceField(label="Vous donnez depuis", required=False)
    donor_name = forms.CharField(label="Votre nom", max_length=120, required=False)
    donor_email = forms.EmailField(label="Votre e-mail (pour le reçu)")
    is_anonymous = forms.BooleanField(label="Contribuer anonymement", required=False)
    hide_amount = forms.BooleanField(label="Masquer le montant", required=False)
    in_honor_of = forms.CharField(
        label="Don au nom de", max_length=120, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : en mémoire de Papa Joseph, au nom de ma famille…"}),
    )
    message = forms.CharField(
        label="Un mot pour l'association", max_length=280, required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Votre message, visible dans le registre public"}),
    )
    # Champ piège invisible : un humain ne le remplit jamais.
    site_web = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))

    def __init__(self, *args, campaign=None, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.campaign = campaign
        codes = available_currencies()
        self.fields["currency"].choices = [(c, c) for c in codes]
        self.fields["donor_country"].choices = country_choices()
        if request is not None:
            guessed = guess_country(request)
            self.fields["donor_country"].initial = guessed if guessed in COUNTRY_NAMES else ""
        if campaign is not None:
            # Devise du pays du donateur si possible (diaspora : CAD, USD, EUR…), sinon celle du projet.
            self.fields["currency"].initial = (
                suggest_currency(request, codes, campaign.currency) if request is not None else campaign.currency
            )

    def clean_site_web(self):
        if self.cleaned_data.get("site_web"):
            raise forms.ValidationError("Requête refusée.")
        return ""

    def clean(self):
        data = super().clean()
        amount, currency, method = data.get("amount"), data.get("currency"), data.get("method")
        if amount is None or not currency or not method:
            return data
        try:
            minor = to_minor(amount, currency)
            validate_donation_amount(minor, currency)
        except MoneyError as exc:
            self.add_error("amount", str(exc))
            return data
        if pick_provider(method, currency, minor) is None:
            self.add_error("method", "Ce moyen de paiement n'est pas disponible pour ce montant dans cette devise.")
        data["amount_minor"] = minor
        return data


class PayoutRequestForm(forms.Form):
    currency = forms.ChoiceField(label="Devise")
    amount = forms.DecimalField(label="Montant à retirer", min_value=Decimal("0.01"), max_digits=14, decimal_places=2, localize=True)
    method = forms.ChoiceField(label="Vers", choices=Payout.Method.choices)
    destination = forms.CharField(
        label="Compte de l'association",
        max_length=120,
        help_text="Numéro Mobile Money / Wave (format international, ex. +237…), IBAN, e-mail PayPal "
        "ou adresse du portefeuille crypto. "
        "Cette donnée est chiffrée.",
    )
    confirm = forms.BooleanField(
        label="Je confirme que ce compte appartient à l'association.",
    )

    def __init__(self, *args, balances: dict[str, int] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.balances = balances or {}
        self.fields["currency"].choices = [(c, c) for c, v in self.balances.items() if v > 0]

    def clean(self):
        data = super().clean()
        if data.get("amount") is not None and data.get("currency"):
            try:
                data["amount_minor"] = to_minor(data["amount"], data["currency"])
            except MoneyError as exc:
                self.add_error("amount", str(exc))
        return data


class BankTransferConfirmForm(forms.Form):
    amount = forms.DecimalField(label="Montant reçu", min_value=Decimal("0.01"), max_digits=14, decimal_places=2, localize=True)
    bank_reference = forms.CharField(label="Référence sur le relevé", max_length=80)

    def __init__(self, *args, currency: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.currency = currency

    def clean(self):
        data = super().clean()
        if data.get("amount") is not None:
            try:
                data["amount_minor"] = to_minor(data["amount"], self.currency)
            except MoneyError as exc:
                self.add_error("amount", str(exc))
        return data

