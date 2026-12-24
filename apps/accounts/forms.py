from django import forms

from .models import User


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone", "country"]
        labels = {"first_name": "Prénom", "last_name": "Nom", "phone": "Téléphone", "country": "Pays (code ISO, ex. CM)"}

    def clean_country(self):
        value = (self.cleaned_data.get("country") or "").strip().upper()
        if value and (len(value) != 2 or not value.isalpha()):
            raise forms.ValidationError("Code pays à deux lettres (ex. CM, SN, FR).")
        return value
