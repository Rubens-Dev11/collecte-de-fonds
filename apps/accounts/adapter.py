from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request) -> bool:
        # Les donateurs n'ont pas besoin de compte ; seuls les membres de l'équipe
        # en ont un, créé par un administrateur.
        return settings.ACCOUNT_ALLOW_SIGNUPS
