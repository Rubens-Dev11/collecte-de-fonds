from django import template

from apps.core.money import format_money

register = template.Library()


@register.filter(name="money")
def money_filter(minor, currency):
    """{{ donation.amount_minor|money:donation.currency }}"""
    if minor is None:
        return ""
    return format_money(minor, currency)


def led_states(percent, has_money=False) -> list[str]:
    """Barre de 10 LED : une par tranche de 10 % ; « half » pour une tranche à moitié atteinte."""
    try:
        percent = max(0, min(100, int(percent)))
    except (TypeError, ValueError):
        percent = 0
    lit = percent // 10
    states = ["on" if i < lit else ("half" if i == lit and percent % 10 >= 5 else "") for i in range(10)]
    if has_money and not any(states):
        states[0] = "half"  # quelque chose a été collecté : la première LED s'allume à moitié
    return states


@register.filter(name="leds")
def leds_filter(progress) -> list[str]:
    return led_states(progress.get("percent", 0), progress.get("total_minor", 0) > 0)
