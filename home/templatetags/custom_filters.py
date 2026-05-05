from django import template

register = template.Library()

@register.filter
def get_grid_item(grid, arg):
    """Template filter to access grid values by 'day_periodId' string."""
    try:
        day, period_id = map(int, str(arg).split('_'))
        return grid.get((day, period_id))
    except (ValueError, AttributeError):
        return None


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
    """Alias for get_item."""
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None


@register.filter
def add_str(value, arg):
    """Concatenate two values as strings. Usage: {{ val1|add_str:val2 }}"""
    return str(value) + str(arg)


@register.filter
def grid_lookup(grid, arg):
    """Look up a timetable grid entry by 'day_periodId' string.
    Usage: {{ grid|grid_lookup:"0_3" }}
    arg can also be passed as an integer day if combined key not available.
    Same as get_grid_item but alias kept for clarity.
    """
    try:
        day, period_id = map(int, str(arg).split('_'))
        return grid.get((day, period_id))
    except (ValueError, AttributeError):
        return None


@register.filter
def mod_by(value, arg):
    """Return value modulo arg. Usage: {{ value|mod_by:8 }}"""
    try:
        return int(value) % int(arg)
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


@register.filter
def attr(obj, attribute):
    """Get attribute from an object by name. Usage: {{ obj|attr:attr_name }}"""
    if obj is None:
        return False
    return getattr(obj, attribute, False)
