"""
Grand livre en partie double.

Comptes :
  provider:<nom>        argent détenu chez le fournisseur de paiement (actif)
  campaign:<id>         fonds collectés pour un projet, pas encore retirés (passif)
  platform:fees         frais internes éventuels (produit)
  payouts:sent          argent versé aux bénéficiaires

Convention : débit > 0, crédit < 0. Chaque écriture est équilibrée par devise.
Le solde d'un projet = -(somme des lignes de son compte).
"""

from collections import defaultdict

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum

from .models import LedgerEntry, LedgerTransaction

FEES_ACCOUNT = "platform:fees"
PAYOUTS_ACCOUNT = "payouts:sent"


class LedgerError(Exception):
    pass


def campaign_account(campaign_id) -> str:
    return f"campaign:{campaign_id}"


def provider_account(provider: str) -> str:
    return f"provider:{provider}"


def post(key: str, kind: str, description: str, lines: list[tuple[str, str, int]], **links) -> LedgerTransaction:
    """
    Enregistre une écriture équilibrée, exactement une fois.
    Si la clé existe déjà, renvoie l'écriture existante sans rien ajouter.
    """
    if len(lines) < 2:
        raise LedgerError("Une écriture comporte au moins deux lignes.")
    totals: dict[str, int] = defaultdict(int)
    for account, currency, amount in lines:
        if not isinstance(amount, int) or amount == 0:
            raise LedgerError("Montant de ligne invalide.")
        totals[currency] += amount
    if any(totals.values()):
        raise LedgerError(f"Écriture déséquilibrée : {dict(totals)}")

    existing = LedgerTransaction.objects.filter(key=key).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            tx = LedgerTransaction.objects.create(key=key, kind=kind, description=description[:255], **links)
            LedgerEntry.objects.bulk_create(
                LedgerEntry(transaction=tx, account=a, currency=c, amount=m) for a, c, m in lines
            )
    except IntegrityError:
        # Course : un autre processus vient d'enregistrer la même clé.
        return LedgerTransaction.objects.get(key=key)
    return tx


def balance(account: str, currency: str) -> int:
    total = LedgerEntry.objects.filter(account=account, currency=currency).aggregate(s=Sum("amount"))["s"]
    return total or 0


def campaign_balances(campaign) -> dict[str, int]:
    """Fonds d'un projet pas encore retirés, par devise (positif)."""
    rows = (
        LedgerEntry.objects.filter(account=campaign_account(campaign.pk))
        .values("currency")
        .annotate(s=Sum("amount"))
        .order_by()
    )
    return {r["currency"]: -r["s"] for r in rows if r["s"]}


def fee_for(amount_minor: int) -> int:
    bps = settings.PAYMENTS["PLATFORM_FEE_BPS"]
    return (amount_minor * bps) // 10_000


def record_donation(donation) -> LedgerTransaction:
    fee = fee_for(donation.amount_minor)
    net = donation.amount_minor - fee
    lines = [
        (provider_account(donation.provider), donation.currency, donation.amount_minor),
        (campaign_account(donation.campaign_id), donation.currency, -net),
    ]
    if fee:
        lines.append((FEES_ACCOUNT, donation.currency, -fee))
    return post(
        f"donation:{donation.pk}:succeeded",
        LedgerTransaction.Kind.DONATION,
        f"Don {donation.reference}",
        lines,
        donation=donation,
    )


def record_refund(donation) -> LedgerTransaction:
    fee = fee_for(donation.amount_minor)
    net = donation.amount_minor - fee
    lines = [
        (provider_account(donation.provider), donation.currency, -donation.amount_minor),
        (campaign_account(donation.campaign_id), donation.currency, net),
    ]
    if fee:
        lines.append((FEES_ACCOUNT, donation.currency, fee))
    return post(
        f"donation:{donation.pk}:refunded",
        LedgerTransaction.Kind.REFUND,
        f"Remboursement {donation.reference}",
        lines,
        donation=donation,
    )


def record_payout(payout) -> LedgerTransaction:
    return post(
        f"payout:{payout.pk}:paid",
        LedgerTransaction.Kind.PAYOUT,
        f"Versement {payout.pk}",
        [
            (campaign_account(payout.campaign_id), payout.currency, payout.amount_minor),
            (PAYOUTS_ACCOUNT, payout.currency, -payout.amount_minor),
        ],
        payout=payout,
    )


def verify_integrity() -> list[str]:
    """Contrôle global : chaque écriture équilibrée, aucune écriture orpheline."""
    problems = []
    rows = (
        LedgerEntry.objects.values("transaction_id", "currency").annotate(s=Sum("amount")).exclude(s=0).order_by()
    )
    for r in rows:
        problems.append(f"Écriture {r['transaction_id']} déséquilibrée en {r['currency']} ({r['s']}).")
    empty = LedgerTransaction.objects.filter(entries__isnull=True)
    for tx in empty:
        problems.append(f"Écriture {tx.pk} sans ligne.")
    return problems
