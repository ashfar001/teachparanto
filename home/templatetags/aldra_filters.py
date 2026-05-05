"""
Custom template filters for Aldra templates.
Usage: {% load aldra_filters %}
"""
from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Access a dict value by key in templates.
    Usage: {{ my_dict|get_item:key_var }}
    """
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None


@register.filter
def lookup(dictionary, key):
    """Alias for get_item.
    Usage: {{ my_dict|lookup:key_var }}
    """
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None
