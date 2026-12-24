from decimal import Decimal

import pytest

from apps.core.immutable import ImmutableRecordError
from apps.core.money import MoneyError, format_money, from_minor, to_minor, validate_donation_amount
from apps.payments import ledger
from apps.payments.models import ExchangeRate, LedgerEntry, LedgerTransaction


class TestMoney:
    def test_minor_units(self):
        assert to_minor("25.50", "EUR") == 2550
        assert to_minor(Decimal("10000"), "XAF") == 10000
        assert from_minor(2550, "EUR") == Decimal("25.50")

    def test_refuses_impossible_fractions(self):
        with pytest.raises(MoneyError):
            to_minor("100.5", "XAF")  # le franc CFA n'a pas de centimes
        with pytest.raises(MoneyError):
            to_minor("1.001", "EUR")
        with pytest.raises(MoneyError):
            to_minor("NaN", "EUR")

    def test_limits_and_step(self):
        validate_donation_amount(5000, "XAF")
        with pytest.raises(MoneyError):
            validate_donation_amount(50, "XAF")  # sous le minimum
        with pytest.raises(MoneyError):
            validate_donation_amount(5003, "XAF")  # pas un multiple de 5
        with pytest.raises(MoneyError):
            validate_donation_amount(10_000_00 + 1, "EUR")  # au-dessus du maximum

    def test_format(self):
        assert format_money(1_250_000, "XAF") == "1\u202f250\u202f000\u202fFCFA"
        assert format_money(2550, "EUR") == "25,50\u202f€"
        assert format_money(999, "USD") == "$9,99"

    def test_unknown_currency(self):
        with pytest.raises(MoneyError):
            to_minor("1", "BTC")


@pytest.mark.django_db
class TestFixedRates:
    def test_eur_xaf_parity_seeded(self):
        assert ExchangeRate.convert(100, "EUR", "XAF") == 656  # 1,00 € ≈ 655,957 F
        assert ExchangeRate.convert(655_957, "XAF", "EUR") == 100_000
        assert ExchangeRate.convert(1000, "XOF", "XAF") == 1000

    def test_missing_rate(self):
        assert ExchangeRate.convert(100, "KES", "XAF") is None


@pytest.mark.django_db
class TestLedger:
    def test_balanced_posting(self):
        tx = ledger.post("k1", "adjustment", "test", [("a", "XAF", 100), ("b", "XAF", -100)])
        assert tx.entries.count() == 2
        assert ledger.balance("a", "XAF") == 100

    def test_unbalanced_rejected(self):
        with pytest.raises(ledger.LedgerError):
            ledger.post("k2", "adjustment", "test", [("a", "XAF", 100), ("b", "XAF", -99)])
        with pytest.raises(ledger.LedgerError):
            ledger.post("k3", "adjustment", "test", [("a", "XAF", 100), ("b", "EUR", -100)])
        assert not LedgerTransaction.objects.exists()

    def test_idempotent(self):
        lines = [("a", "XAF", 100), ("b", "XAF", -100)]
        first = ledger.post("same", "adjustment", "test", lines)
        second = ledger.post("same", "adjustment", "test", lines)
        assert first.pk == second.pk
        assert LedgerEntry.objects.count() == 2

    def test_entries_are_immutable(self):
        tx = ledger.post("k4", "adjustment", "test", [("a", "XAF", 100), ("b", "XAF", -100)])
        entry = tx.entries.first()
        entry.amount = 1
        with pytest.raises(ImmutableRecordError):
            entry.save()
        with pytest.raises(ImmutableRecordError):
            entry.delete()
        with pytest.raises(ImmutableRecordError):
            LedgerEntry.objects.update(amount=5)
        with pytest.raises(ImmutableRecordError):
            LedgerEntry.objects.all().delete()

    def test_integrity_check_clean(self):
        ledger.post("k5", "adjustment", "test", [("a", "XAF", 100), ("b", "XAF", -100)])
        assert ledger.verify_integrity() == []
