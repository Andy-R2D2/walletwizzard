# app/services/forms.py
# Small helpers shared by every form: they read what the user typed, check it,
# and raise FormError with a clear message when something is wrong.

import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

MAX_AMOUNT = 10_000_000          # largest amount accepted in a form
FIRST_DATE = date(2000, 1, 1)    # oldest date accepted in a form


class FormError(ValueError):
    """A problem in a form. The message is shown to the user."""


# ── Dates and money ───────────────────────────────────────

def now():
    """Current date and time in Ontario (servers usually run on UTC)."""
    return datetime.now(ZoneInfo('America/Toronto'))


def today():
    """Current date in Ontario."""
    return now().date()


def money(amount):
    """Format a number as money: -1234.5 -> '-$1,234.50'."""
    amount = round(amount, 2)
    sign   = '-' if amount < 0 else ''
    return f'{sign}${abs(amount):,.2f}'


# ── Reading form fields ───────────────────────────────────

def read_text(form, field, label, max_length, required=True):
    """Read a text field. Returns None when an optional field is empty."""
    text = form.get(field, '').strip()
    if not text:
        if required:
            raise FormError(f'{label} is required.')
        return None
    if len(text) > max_length:
        raise FormError(f'{label} must be {max_length} characters or fewer.')
    return text


def read_amount(form, field, label='Amount', allow_zero=False, allow_negative=False):
    """Read an amount of money, rounded to the cent. Empty means 0 if allow_zero."""
    text = form.get(field, '').strip()
    if not text and allow_zero:
        return 0.0

    try:
        amount = float(text)
    except ValueError:
        raise FormError(f'{label} must be a number.') from None

    # float() also accepts "nan" and "inf", which would break every total
    if not math.isfinite(amount):
        raise FormError(f'{label} must be a number.')

    amount = round(amount, 2)
    if (amount < 0 and not allow_negative) or (amount == 0 and not allow_zero):
        raise FormError(f'{label} must be a positive number.')
    if abs(amount) > MAX_AMOUNT:
        raise FormError(f'{label} is too large.')
    return amount


def read_date(form, field='date', label='Date'):
    """Read a date. Empty means today. Allows 2000 up to one year from now."""
    text = form.get(field, '').strip()
    if not text:
        return today()

    try:
        value = date.fromisoformat(text)
    except ValueError:
        raise FormError(f'{label} is not a valid date.') from None

    if value < FIRST_DATE or value > today() + timedelta(days=366):
        raise FormError(f'{label} must be between 2000 and one year from now.')
    return value


def read_deadline(form, field='deadline'):
    """Read the deadline of a goal: after today, and within 30 years."""
    text = form.get(field, '').strip()
    if not text:
        raise FormError('Please choose a target date.')

    try:
        value = date.fromisoformat(text)
    except ValueError:
        raise FormError('The target date is not a valid date.') from None

    if value <= today():
        raise FormError('The target date must be in the future.')
    if value > today() + timedelta(days=30 * 366):
        raise FormError('The target date must be within 30 years.')
    return value


def read_choice(form, field, label, choices):
    """Read a menu. Only the listed choices are accepted."""
    value = form.get(field, '').strip()
    if value not in choices:
        raise FormError(f'Please choose a valid {label}.')
    return value