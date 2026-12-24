"""Convertisseur de devises (indicatif) : toutes les devises connues de la source de taux."""

from decimal import Decimal

from django import forms
from django.conf import settings

from apps.core.geo import suggest_currency
from apps.core.money import CURRENCIES, format_major_any

from .rates import convert_major, last_update, rate_table

MAX_AMOUNT = Decimal("1000000000000")


def currency_label(code: str) -> str:
    return f"{code} — {CURRENCIES[code].name}" if code in CURRENCIES else code


def ordered_codes(table: dict) -> list[str]:
    """Devise de l'association, puis devises de paiement, puis toutes les autres (ordre alphabétique)."""
    home = settings.HOME_CURRENCY
    first = [home] if home in table else []
    payable = sorted(c for c in CURRENCIES if c in table and c != home)
    others = sorted(c for c in table if c not in CURRENCIES and c != home)
    return first + payable + others


class ConverterForm(forms.Form):
    amount = forms.DecimalField(
        label="Montant", min_value=Decimal("0"), max_value=MAX_AMOUNT, max_digits=18, decimal_places=4, localize=True
    )
    source = forms.ChoiceField(label="De")
    target = forms.ChoiceField(label="Vers")

    def __init__(self, *args, codes: list[str], **kwargs):
        kwargs.setdefault("auto_id", "conv_%s")
        super().__init__(*args, **kwargs)
        choices = [(c, currency_label(c)) for c in codes]
        self.fields["source"].choices = choices
        self.fields["target"].choices = choices
        self.fields["amount"].widget.attrs.update({"inputmode": "decimal", "autocomplete": "off"})


def converter_context(request, data=None) -> dict:
    table = rate_table()
    codes = ordered_codes(table)
    home = settings.HOME_CURRENCY
    payable = [c for c in CURRENCIES if c in table]
    source = suggest_currency(request, payable, fallback="EUR")
    if source == home:
        source = "EUR" if home != "EUR" else "USD"
    initial = {"amount": Decimal(100), "source": source, "target": home}

    bound = data is not None and any(k in data for k in ("amount", "source", "target"))
    form = ConverterForm(data if bound else None, codes=codes, initial=initial)
    values = form.cleaned_data if bound and form.is_valid() else initial
    result = convert_major(values["amount"], values["source"], values["target"])
    return {
        "form": form,
        "result": format_major_any(result, values["target"]) if result is not None else "",
        "source_text": format_major_any(values["amount"], values["source"]),
        "rates": {code: str(rate) for code, rate in table.items()},
        "updated": last_update(),
        "attribution": settings.EXCHANGE_RATES["ATTRIBUTION"],
        "attribution_url": settings.EXCHANGE_RATES["ATTRIBUTION_URL"],
        "home": home,
        "count": len(codes),
    }
