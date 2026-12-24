from django import template

from apps.core.money import format_money

register = template.Library()


@register.filter(name="money")
def money_filter(minor, currency):
    """{{ donation.amount_minor|money:donation.currency }}"""
    if minor is None:
        return ""
    return format_money(minor, currency)
