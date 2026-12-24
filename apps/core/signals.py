"""Audit des événements d'authentification."""

from allauth.account.signals import password_changed, password_reset, user_signed_up
from allauth.mfa.signals import (
    authentication_failed,
    authenticator_added,
    authenticator_removed,
    authenticator_reset,
)
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .audit import log_event


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    log_event("auth.login", request=request, actor=user)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log_event("auth.logout", request=request, actor=user)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    # Django masque déjà le mot de passe ; on ne garde que l'identifiant tenté.
    attempted = str(credentials.get("email") or credentials.get("username") or "")[:254]
    log_event("auth.login_failed", request=request, level="warning", attempted=attempted)


@receiver(user_signed_up)
def on_signup(sender, request, user, **kwargs):
    log_event("auth.signup", request=request, actor=user)


@receiver(password_changed)
def on_password_changed(sender, request, user, **kwargs):
    log_event("auth.password_changed", request=request, actor=user, level="warning")


@receiver(password_reset)
def on_password_reset(sender, request, user, **kwargs):
    log_event("auth.password_reset", request=request, actor=user, level="warning")


@receiver(authenticator_added)
def on_mfa_added(sender, request, user, authenticator, **kwargs):
    log_event("mfa.added", request=request, actor=user, type=authenticator.type)


@receiver(authenticator_removed)
def on_mfa_removed(sender, request, user, authenticator, **kwargs):
    log_event("mfa.removed", request=request, actor=user, level="warning", type=authenticator.type)


@receiver(authenticator_reset)
def on_mfa_reset(sender, request, user, authenticator, **kwargs):
    log_event("mfa.reset", request=request, actor=user, level="warning", type=authenticator.type)


@receiver(authentication_failed)
def on_mfa_failed(sender, request, user, **kwargs):
    log_event("mfa.failed", request=request, actor=user, level="warning")
