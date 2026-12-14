"""Checks for values typed into forms."""
import math

from flask import request


class FormError(Exception):
    """A form value that cannot be accepted. The message is shown to the user."""


def form_number(name, label, cast=int, minimum=0, maximum=1_000_000, optional=False):
    """Read a number from the submitted form and keep it within sensible limits."""
    raw = request.form.get(name, '').strip()
    if optional and not raw:
        return None
    try:
        value = cast(raw)
    except (ValueError, OverflowError):
        raise FormError(f'{label} must be a {"whole number" if cast is int else "number"}.')
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise FormError(f'{label} must be between {minimum} and {maximum}.')
    return value


def form_text(name, label, maximum=200, required=True):
    """Read trimmed text from the submitted form."""
    value = request.form.get(name, '').strip()
    if required and not value:
        raise FormError(f'{label} is required.')
    if len(value) > maximum:
        raise FormError(f'{label} can be up to {maximum} characters.')
    return value
