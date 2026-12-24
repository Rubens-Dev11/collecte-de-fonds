"""Contrôles exécutés au démarrage : refusent une configuration de production dangereuse."""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=False)
def production_safety(app_configs, **kwargs):
    issues = []
    payments = settings.PAYMENTS

    if not settings.FIELD_ENCRYPTION_KEYS:
        cls = Warning if settings.DEBUG else Error
        issues.append(
            cls(
                "FIELD_ENCRYPTION_KEYS est vide : les coordonnées de versement ne peuvent pas être chiffrées.",
                hint="python manage.py generate_encryption_key",
                id="collecte.E001",
            )
        )

    if payments["SANDBOX_ENABLED"] and not settings.DEBUG:
        issues.append(
            Error(
                "Le fournisseur de paiement fictif (bac à sable) est activé hors mode DEBUG.",
                hint="PAYMENTS_SANDBOX_ENABLED=False en production.",
                id="collecte.E002",
            )
        )

    if not settings.DEBUG and not settings.SITE_URL.startswith("https://"):
        issues.append(Error("SITE_URL doit être en https:// en production.", id="collecte.E003"))

    webhook_secrets = {
        "STRIPE": ("SECRET_KEY", "WEBHOOK_SECRET"),
        "PAYPAL": ("CLIENT_ID", "WEBHOOK_ID"),
        "FLUTTERWAVE": ("SECRET_KEY", "WEBHOOK_HASH"),
        "WAVE": ("API_KEY", "WEBHOOK_SECRET"),
        "BTCPAY": ("API_KEY", "WEBHOOK_SECRET"),
    }
    for provider, (key, secret) in webhook_secrets.items():
        conf = payments.get(provider, {})
        if conf.get(key) and not conf.get(secret):
            issues.append(
                Warning(
                    f"{provider} est configuré sans {secret} : ses webhooks seront refusés.",
                    hint="Les paiements seront tout de même confirmés au retour du donateur "
                    "et par la commande reconcile_payments.",
                    id="collecte.W001",
                )
            )

    nowpayments = payments.get("NOWPAYMENTS", {})
    if nowpayments.get("API_KEY") and not nowpayments.get("IPN_SECRET"):
        cls = Warning if settings.DEBUG else Error
        issues.append(
            cls(
                "NOWPayments est configuré sans NOWPAYMENTS_IPN_SECRET : les dons en crypto ne pourraient jamais être confirmés.",
                hint="Générez la clé IPN dans le tableau de bord NOWPayments (Settings → Payments → IPN).",
                id="collecte.E004",
            )
        )

    btcpay_url = payments.get("BTCPAY", {}).get("URL", "")
    if btcpay_url and not settings.DEBUG and not btcpay_url.startswith("https://"):
        issues.append(Error("BTCPAY_URL doit être en https:// en production.", id="collecte.E005"))
    return issues
