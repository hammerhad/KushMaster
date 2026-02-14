"""Custom template tags for stats display."""

from django import template

register = template.Library()


@register.filter(name="get_attr")
def get_attr(obj, key):
    """Get attribute or dict key from an object."""
    if isinstance(obj, dict):
        return obj.get(key, None)
    return getattr(obj, key, None)


@register.filter(name="get_item")
def get_item(dictionary, key):
    """Get item from a dictionary."""
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None


@register.filter(name="form_chars")
def form_chars(form_string):
    """Convert form string to list of characters."""
    if not form_string:
        return []
    return list(str(form_string))


@register.filter(name="multiply")
def multiply(value, arg):
    """Multiply a value."""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0


@register.filter(name="percentage")
def percentage(value, total):
    """Calculate percentage."""
    try:
        if float(total) == 0:
            return 0
        return round(float(value) / float(total) * 100, 1)
    except (ValueError, TypeError):
        return 0
