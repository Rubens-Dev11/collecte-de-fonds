from decimal import Decimal

from django.db import migrations

from apps.core.immutable import make_trigger_operation

# Parités fixes garanties par le Trésor français (BEAC et BCEAO).
FIXED = [("EUR", "XAF", Decimal("655.957")), ("EUR", "XOF", Decimal("655.957")), ("XAF", "XOF", Decimal("1"))]


def seed_rates(apps, schema_editor):
    ExchangeRate = apps.get_model("payments", "ExchangeRate")
    for base, quote, rate in FIXED:
        ExchangeRate.objects.update_or_create(base=base, quote=quote, defaults={"rate": rate, "is_fixed": True})


def unseed_rates(apps, schema_editor):
    ExchangeRate = apps.get_model("payments", "ExchangeRate")
    for base, quote, _ in FIXED:
        ExchangeRate.objects.filter(base=base, quote=quote).delete()


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]
    operations = [
        make_trigger_operation("payments_ledgertransaction"),
        make_trigger_operation("payments_ledgerentry"),
        migrations.RunPython(seed_rates, unseed_rates),
    ]
