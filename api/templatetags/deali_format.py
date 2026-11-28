from django import template

register = template.Library()


@register.filter
def format_clp(value):
    try:
        return f"${int(value):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "$0"
