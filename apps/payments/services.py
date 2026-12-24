"""
Logique métier des paiements. Les vues ne font qu'appeler ces fonctions.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone

from apps.core.audit import log_event
from apps.core.money import MoneyError, format_money, get_currency, validate_donation_amount

from . import ledger
from .models import Donation, Payout, WebhookEvent
from .providers import CheckoutUrls, InvalidWebhook, ProviderError, VerifiedPayment, get_provider
from .routing import pick_provider

logger = logging.getLogger("apps.payments")


class DonationError(Exception):
    """Erreur présentable au donateur."""


class PayoutError(Exception):
    """Règle de retrait non respectée."""


# ---------------------------------------------------------------------------
# Dons
# ---------------------------------------------------------------------------
def checkout_urls(donation: Donation) -> CheckoutUrls:
    base = settings.SITE_URL  # jamais l'en-tête Host de la requête
    return CheckoutUrls(
        return_url=base + reverse("donation_return", args=[donation.pk]),
        cancel_url=base + reverse("donation_return", args=[donation.pk]) + "?annule=1",
        notify_url=base + reverse("payment_webhook", args=[donation.provider]),
    )


def create_donation(
    *, campaign, amount_minor: int, currency: str, method: str, donor_email: str,
    donor_name: str = "", is_anonymous: bool = False, message: str = "", user=None, ip: str = "", request=None,
    donor_country: str = "", hide_amount: bool = False, in_honor_of: str = "",
) -> Donation:
    if not campaign.is_accepting_donations:
        raise DonationError("Ce projet n'accepte plus de dons.")
    try:
        get_currency(currency)
        validate_donation_amount(amount_minor, currency)
    except MoneyError as exc:
        raise DonationError(str(exc)) from exc

    provider = pick_provider(method, currency, amount_minor)
    if provider is None:
        raise DonationError("Ce moyen de paiement n'est pas disponible pour ce montant dans cette devise.")

    donation = Donation.objects.create(
        campaign=campaign,
        amount_minor=amount_minor,
        currency=currency,
        method=method,
        provider=provider.name,
        donor_email=donor_email.strip().lower(),
        donor_name=donor_name.strip(),
        is_anonymous=is_anonymous,
        hide_amount=hide_amount,
        donor_country=(donor_country or "").upper()[:2],
        in_honor_of=in_honor_of.strip()[:120],
        message=message.strip(),
        donor_user=user if user is not None and user.is_authenticated else None,
        client_ip=ip or None,
    )
    try:
        session = provider.create_checkout(donation, checkout_urls(donation))
    except ProviderError as exc:
        donation.status = Donation.Status.FAILED
        donation.review_reason = str(exc)[:255]
        donation.save(update_fields=["status", "review_reason", "updated_at"])
        log_event("donation.checkout_failed", request=request, target=donation, level="warning", error=str(exc))
        raise DonationError("Le service de paiement est momentanément indisponible. Réessayez dans un instant.") from exc

    if not provider.is_allowed_checkout_url(session.checkout_url):
        # Ne jamais rediriger un donateur vers un domaine inattendu.
        donation.status = Donation.Status.FAILED
        donation.needs_review = True
        donation.review_reason = "URL de paiement hors domaine autorisé"
        donation.save(update_fields=["status", "needs_review", "review_reason", "updated_at"])
        log_event("donation.checkout_url_rejected", request=request, target=donation, level="critical", url=session.checkout_url[:200])
        raise DonationError("Le service de paiement a renvoyé une réponse inattendue.")

    donation.checkout_url = session.checkout_url
    donation.provider_reference = session.provider_reference
    donation.status = Donation.Status.PENDING
    donation.save(update_fields=["checkout_url", "provider_reference", "status", "updated_at"])
    log_event(
        "donation.created", request=request, target=donation,
        amount=donation.amount_minor, currency=currency, method=method, provider=provider.name,
    )
    if method == "bank_transfer":
        transaction.on_commit(lambda: send_bank_transfer_instructions(donation.pk))
    return donation


def refresh_donation(donation: Donation, hints: dict | None = None, *, min_interval: int = 0) -> Donation:
    """Relit le statut côté fournisseur (source de vérité) et l'applique."""
    if donation.status == Donation.Status.REFUNDED:
        return donation
    if min_interval and donation.last_checked_at and timezone.now() - donation.last_checked_at < timedelta(seconds=min_interval):
        return donation
    provider = get_provider(donation.provider)
    if not provider.is_configured():
        return donation
    try:
        verified = provider.fetch_status(donation, hints or {})
    except ProviderError as exc:
        logger.warning("fetch_status failed donation=%s provider=%s: %s", donation.reference, donation.provider, exc)
        Donation.objects.filter(pk=donation.pk).update(last_checked_at=timezone.now())
        return donation
    return apply_verified_status(donation.pk, verified)


def apply_verified_status(donation_pk, verified: VerifiedPayment) -> Donation:
    with transaction.atomic():
        donation = Donation.objects.select_for_update().get(pk=donation_pk)
        donation.last_checked_at = timezone.now()
        fields = ["last_checked_at", "updated_at"]

        if verified.status == Donation.Status.SUCCEEDED:
            if verified.amount_minor != donation.amount_minor or (verified.currency or "").upper() != donation.currency:
                donation.needs_review = True
                donation.review_reason = (
                    f"Montant confirmé incohérent : attendu {donation.amount_minor} {donation.currency}, "
                    f"reçu {verified.amount_minor} {verified.currency}"
                )[:255]
                donation.save(update_fields=fields + ["needs_review", "review_reason"])
                log_event(
                    "donation.amount_mismatch", target=donation, level="critical",
                    expected=donation.amount_minor, received=verified.amount_minor, currency=verified.currency,
                )
                return donation

        if verified.review_reason and not donation.needs_review:
            donation.needs_review = True
            donation.review_reason = verified.review_reason[:255]
            fields += ["needs_review", "review_reason"]
            log_event("donation.flagged", target=donation, level="warning", reason=verified.review_reason[:255])

        if verified.provider_payment_id and verified.provider_payment_id != donation.provider_payment_id:
            donation.provider_payment_id = verified.provider_payment_id[:128]
            fields.append("provider_payment_id")

        new_status = verified.status
        if new_status == donation.status or (
            new_status == Donation.Status.PENDING and donation.status != Donation.Status.CREATED
        ):
            donation.save(update_fields=fields)
            return donation
        if not donation.can_transition_to(new_status):
            donation.save(update_fields=fields)
            log_event("donation.transition_refused", target=donation, level="warning", current=donation.status, proposed=new_status)
            return donation

        previous = donation.status
        donation.status = new_status
        fields.append("status")
        if new_status == Donation.Status.SUCCEEDED:
            donation.paid_at = timezone.now()
            fields.append("paid_at")
        donation.save(update_fields=fields)

        if new_status == Donation.Status.SUCCEEDED:
            ledger.record_donation(donation)
            transaction.on_commit(lambda: send_receipt(donation.pk))
        elif new_status == Donation.Status.REFUNDED:
            ledger.record_refund(donation)
        log_event("donation.status_changed", target=donation, previous=previous, status=new_status, raw=verified.raw_status)
        return donation


def send_receipt(donation_pk) -> None:
    donation = Donation.objects.select_related("campaign").get(pk=donation_pk)
    if donation.receipt_sent_at or donation.status != Donation.Status.SUCCEEDED:
        return
    amount = format_money(donation.amount_minor, donation.currency)
    body = (
        f"Bonjour{(' ' + donation.donor_name) if donation.donor_name else ''},\n\n"
        f"Merci pour votre don de {amount} au projet « {donation.campaign.title} ».\n"
        f"Référence : {donation.reference}\n"
        f"Date : {timezone.localtime(donation.paid_at):%d/%m/%Y %H:%M}\n\n"
        f"Suivre le projet : {settings.SITE_URL}{donation.campaign.get_absolute_url()}\n\n"
        f"— L'équipe {settings.ORGANIZATION_NAME}\n"
        "Nous ne vous demanderons jamais vos codes ou mots de passe par e-mail ou téléphone."
    )
    try:
        send_mail(f"Merci pour votre don — {donation.reference}", body, None, [donation.donor_email])
    except Exception:  # l'envoi d'e-mail ne doit jamais bloquer un paiement
        logger.exception("receipt email failed donation=%s", donation.reference)
        return
    Donation.objects.filter(pk=donation.pk).update(receipt_sent_at=timezone.now())


def send_bank_transfer_instructions(donation_pk) -> None:
    from .providers.bank_transfer import build as build_bank

    donation = Donation.objects.select_related("campaign").get(pk=donation_pk)
    lines = "\n".join(f"  {label} : {value}" for label, value in build_bank().account_lines(donation.currency))
    amount = format_money(donation.amount_minor, donation.currency)
    body = (
        f"Bonjour{(' ' + donation.donor_name) if donation.donor_name else ''},\n\n"
        f"Merci de soutenir « {donation.campaign.title} ». Pour finaliser votre don de {amount} par virement :\n\n"
        f"{lines}\n"
        f"  Montant : {amount}\n"
        f"  Motif / référence (obligatoire) : {donation.reference}\n\n"
        "Recopiez la référence telle quelle : c'est elle qui relie votre virement à votre don.\n"
        "Nous vous enverrons un reçu dès que les fonds apparaîtront sur notre relevé (1 à 5 jours ouvrés selon le pays).\n\n"
        f"Suivre votre don : {settings.SITE_URL}{reverse('bank_transfer_instructions', args=[donation.pk])}\n\n"
        f"— L'équipe {settings.ORGANIZATION_NAME}\n"
        "Nous ne vous demanderons jamais de virer sur un autre compte que celui indiqué sur notre site."
    )
    try:
        send_mail(f"Votre virement — référence {donation.reference}", body, None, [donation.donor_email])
    except Exception:
        logger.exception("bank transfer instructions email failed donation=%s", donation.reference)


class BankTransferError(Exception):
    pass


def confirm_bank_transfer(donation: Donation, actor, *, amount_minor: int, bank_reference: str, request=None) -> Donation:
    """L'équipe constate le virement sur le relevé : le don est confirmé et comptabilisé."""
    from allauth.mfa.utils import is_mfa_enabled

    if donation.method != "bank_transfer" or donation.provider != "bank_transfer":
        raise BankTransferError("Ce don n'est pas un virement bancaire.")
    if not (actor.is_staff and actor.has_perm("payments.change_donation")):
        raise BankTransferError("Réservé à l'équipe habilitée.")
    if not is_mfa_enabled(actor):
        raise BankTransferError("Activez la double authentification avant de confirmer un virement.")
    if donation.status == Donation.Status.SUCCEEDED:
        raise BankTransferError("Ce virement est déjà confirmé.")
    bank_reference = (bank_reference or "").strip()
    if not bank_reference:
        raise BankTransferError("Indiquez la référence de l'opération sur le relevé bancaire.")
    if amount_minor <= 0:
        raise BankTransferError("Montant reçu invalide.")
    expected = donation.amount_minor
    if amount_minor != expected:
        # Les banques prélèvent souvent des frais en route : le don retenu est ce qui est réellement arrivé.
        with transaction.atomic():
            locked = Donation.objects.select_for_update().get(pk=donation.pk)
            if locked.status == Donation.Status.SUCCEEDED:
                raise BankTransferError("Ce virement est déjà confirmé.")
            locked.amount_minor = amount_minor
            locked.review_reason = (
                f"Virement : annoncé {format_money(expected, donation.currency)}, "
                f"reçu {format_money(amount_minor, donation.currency)}"
            )[:255]
            locked.save(update_fields=["amount_minor", "review_reason", "updated_at"])
    log_event(
        "donation.bank_transfer_confirmed", request=request, actor=actor, target=donation,
        expected=expected, received=amount_minor, currency=donation.currency, bank_reference=bank_reference[:80],
    )
    return apply_verified_status(
        donation.pk,
        VerifiedPayment(
            status=Donation.Status.SUCCEEDED, amount_minor=amount_minor, currency=donation.currency,
            provider_payment_id=bank_reference[:128], raw_status=f"confirmé par {actor.email}",
        ),
    )


# ---------------------------------------------------------------------------
# Webhooks
# ---------------------------------------------------------------------------
def handle_webhook(provider_name: str, request) -> str:
    provider = get_provider(provider_name)
    if not provider.is_configured():
        raise InvalidWebhook("fournisseur non configuré")
    note = provider.parse_webhook(request)  # lève InvalidWebhook si non authentifié

    try:
        with transaction.atomic():
            event = WebhookEvent.objects.create(provider=provider_name, event_id=note.event_id[:255], payload=note.payload)
    except IntegrityError:
        existing = WebhookEvent.objects.get(provider=provider_name, event_id=note.event_id[:255])
        if existing.processed_at:
            return "duplicate"
        event = existing

    donation = _find_donation(provider_name, note)
    if donation is None:
        _finish(event, "unknown_donation")
        return "unknown_donation"

    event.donation = donation
    event.save(update_fields=["donation"])
    try:
        verified = provider.fetch_status(donation, note.hints)
    except ProviderError:
        # Non marqué comme traité : le fournisseur renverra la notification.
        event.error = "vérification serveur impossible"
        event.save(update_fields=["error"])
        raise
    refreshed = apply_verified_status(donation.pk, verified)
    _finish(event, f"status:{refreshed.status}")
    return "processed"


def _find_donation(provider_name: str, note) -> Donation | None:
    qs = Donation.objects.filter(provider=provider_name)
    if note.reference:
        found = qs.filter(reference=note.reference).first()
        if found:
            return found
    if note.provider_reference:
        found = qs.filter(provider_reference=note.provider_reference).first()
        if found:
            return found
    if note.provider_payment_id:
        return qs.filter(provider_payment_id=note.provider_payment_id).first()
    return None


def _finish(event: WebhookEvent, result: str) -> None:
    event.processed_at = timezone.now()
    event.result = result
    event.save(update_fields=["processed_at", "result", "donation"])


def reconcile_pending(max_age_days: int = 7, min_age_seconds: int = 60) -> dict:
    """Relit les dons en attente (filet de sécurité si un webhook s'est perdu)."""
    now = timezone.now()
    # Un virement bancaire peut arriver jusqu'à EXPIRY_DAYS jours après l'annonce : on le relit
    # au-delà de max_age_days pour qu'il passe « expiré » à l'échéance (relecture locale, sans appel réseau).
    transfer_days = settings.PAYMENTS.get("BANK_TRANSFER", {}).get("EXPIRY_DAYS", 21) + 2
    qs = Donation.objects.filter(
        status__in=[Donation.Status.PENDING, Donation.Status.CREATED],
        created_at__lte=now - timedelta(seconds=min_age_seconds),
    ).filter(
        Q(created_at__gte=now - timedelta(days=max_age_days))
        | Q(provider="bank_transfer", created_at__gte=now - timedelta(days=transfer_days))
    )
    stats = {"checked": 0}
    for donation in qs.iterator():
        updated = refresh_donation(donation)
        stats["checked"] += 1
        stats[updated.status] = stats.get(updated.status, 0) + 1
    return stats


# ---------------------------------------------------------------------------
# Retraits vers les comptes de l'association (règle des quatre yeux)
# ---------------------------------------------------------------------------
def available_for_payout(campaign, currency: str) -> int:
    owed = ledger.campaign_balances(campaign).get(currency, 0)
    reserved = (
        Payout.objects.filter(
            campaign=campaign, currency=currency, status__in=[Payout.Status.REQUESTED, Payout.Status.APPROVED]
        ).aggregate(s=Sum("amount_minor"))["s"]
        or 0
    )
    return max(0, owed - reserved)


def request_payout(*, campaign, user, amount_minor: int, currency: str, method: str, destination: str, request=None) -> Payout:
    from allauth.mfa.utils import is_mfa_enabled

    from apps.campaigns.models import Campaign

    if not (user.is_staff and user.has_perm("payments.add_payout")):
        raise PayoutError("Réservé à l'équipe de l'association.")
    if not is_mfa_enabled(user):
        raise PayoutError("Activez la double authentification avant de demander un retrait.")
    if amount_minor <= 0:
        raise PayoutError("Montant invalide.")
    if not destination.strip():
        raise PayoutError("Indiquez la destination du retrait.")

    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=campaign.pk)  # sérialise les retraits d'un projet
        available = available_for_payout(campaign, currency)
        if amount_minor > available:
            raise PayoutError(f"Montant supérieur au solde disponible ({format_money(available, currency)}).")
        payout = Payout(
            campaign=campaign, requested_by=user, amount_minor=amount_minor, currency=currency, method=method
        )
        payout.set_destination(destination)
        payout.save()
    log_event("payout.requested", request=request, target=payout, level="warning", amount=amount_minor, currency=currency)
    return payout


def four_eyes() -> bool:
    return settings.PAYMENTS["PAYOUT_FOUR_EYES"]


def _check_reviewer(payout: Payout, actor) -> None:
    if not (actor.is_staff and actor.has_perm("payments.change_payout")):
        raise PayoutError("Réservé à l'équipe de l'association.")
    if four_eyes() and actor.pk == payout.requested_by_id:
        raise PayoutError("Une autre personne que le demandeur doit valider ce retrait (règle des quatre yeux).")


def approve_payout(payout: Payout, actor, request=None) -> Payout:
    with transaction.atomic():
        payout = Payout.objects.select_for_update().select_related("campaign").get(pk=payout.pk)
        _check_reviewer(payout, actor)
        if payout.status != Payout.Status.REQUESTED:
            raise PayoutError("Seul un retrait demandé peut être approuvé.")
        payout.status = Payout.Status.APPROVED
        payout.approved_by = actor
        payout.approved_at = timezone.now()
        payout.save(update_fields=["status", "approved_by", "approved_at"])
    log_event("payout.approved", request=request, actor=actor, target=payout, level="warning", four_eyes=four_eyes())
    return payout


def reject_payout(payout: Payout, actor, reason: str, request=None) -> Payout:
    with transaction.atomic():
        payout = Payout.objects.select_for_update().select_related("campaign").get(pk=payout.pk)
        _check_reviewer(payout, actor)
        if payout.status not in (Payout.Status.REQUESTED, Payout.Status.APPROVED):
            raise PayoutError("Ce retrait ne peut plus être refusé.")
        payout.status = Payout.Status.REJECTED
        payout.rejection_reason = reason[:255]
        payout.save(update_fields=["status", "rejection_reason"])
    log_event("payout.rejected", request=request, actor=actor, target=payout, level="warning", reason=reason)
    return payout


def mark_payout_paid(payout: Payout, actor, external_reference: str, request=None) -> Payout:
    from apps.campaigns.models import Campaign

    if not external_reference.strip():
        raise PayoutError("Indiquez la référence du virement effectué.")
    with transaction.atomic():
        payout = Payout.objects.select_for_update().select_related("campaign").get(pk=payout.pk)
        _check_reviewer(payout, actor)
        if payout.status != Payout.Status.APPROVED:
            raise PayoutError("Seul un retrait approuvé peut être marqué comme versé.")
        if four_eyes() and payout.approved_by_id == actor.pk:
            raise PayoutError("La personne qui a approuvé ne peut pas confirmer le virement (règle des quatre yeux).")
        Campaign.objects.select_for_update().get(pk=payout.campaign_id)
        owed = ledger.campaign_balances(payout.campaign).get(payout.currency, 0)
        if payout.amount_minor > owed:
            raise PayoutError("Solde insuffisant : retrait bloqué.")
        payout.status = Payout.Status.PAID
        payout.paid_by = actor
        payout.paid_at = timezone.now()
        payout.external_reference = external_reference.strip()[:128]
        payout.save(update_fields=["status", "paid_by", "paid_at", "external_reference"])
        ledger.record_payout(payout)
    log_event(
        "payout.paid", request=request, actor=actor, target=payout, level="warning",
        reference=payout.external_reference, four_eyes=four_eyes(),
    )
    return payout
