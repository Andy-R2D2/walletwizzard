# app/services/entries.py
# Helpers for adding, finding and restoring incomes and expenses.

from datetime import date, datetime, timedelta, timezone

from flask import session

from app import db
from app.models.expense import Expense
from app.models.income import Income
from app.models.user import User

# What can be restored: name -> (table, columns to remember)
RESTORABLE = {
    'expense': (Expense, ('category', 'description', 'amount_actual', 'date')),
    'income':  (Income,  ('source', 'description', 'amount', 'date')),
}

# First guess for shops the user has never entered before
KNOWN_SHOPS = {
    'Food':          ('tim hortons', 'mcdonald', 'subway', 'starbucks', 'pizza', 'restaurant', 'uber eats',
                      'doordash', 'skip', 'metro', 'loblaws', 'no frills', 'freshco', 'food basics', 'sobeys',
                      'iga', 'maxi', 'grocery', 'groceries', 'lunch', 'dinner', 'coffee'),
    'Transport':     ('uber', 'lyft', 'presto', 'go transit', 'bus', 'taxi', 'parking', 'gas', 'esso', 'shell',
                      'petro', 'ultramar'),
    'Entertainment': ('cineplex', 'netflix', 'spotify', 'steam', 'playstation', 'xbox', 'movie', 'concert'),
    'Health':        ('shoppers', 'rexall', 'pharmacy', 'jean coutu', 'pharmaprix', 'dentist', 'gym'),
    'Education':     ('tuition', 'textbook', 'bookstore', 'course'),
    'Clothing':      ('h&m', 'zara', 'winners', 'nike', 'uniqlo', 'shoes'),
    'Housing':       ('rent', 'ikea'),
    'Utilities':     ('hydro', 'internet', 'rogers', 'bell', 'fido', 'telus', 'phone', 'koodo'),
}


# ── Double clicks ─────────────────────────────────────────

def is_double_click(row):
    """
    True when exactly the same entry was saved less than 10 seconds ago.
    Locking the user makes two simultaneous clicks wait for each other.
    """
    db.session.query(User.id).filter_by(id=row.user_id).with_for_update().first()

    # Save the time in UTC without a time zone. Otherwise PostgreSQL would convert it
    # to the zone of the computer, and the comparison below would be wrong.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row.created_at = now

    model      = type(row)
    _, columns = next(value for value in RESTORABLE.values() if value[0] is model)
    margin     = timedelta(seconds=10)
    return model.query.filter_by(
        user_id=row.user_id, **{column: getattr(row, column) for column in columns}
    ).filter(model.created_at.between(now - margin, now + margin)).first() is not None


# ── Category suggestion ───────────────────────────────────

def suggest_category(user_id, text):
    """
    Guess the category from the shop name:
    first what this user chose last time, then a short list of known shops.
    """
    text = text.strip()
    if len(text) < 3:
        return None    # too short to guess

    # autoescape: a "%" typed by the user is searched as a normal character
    last = Expense.query.filter(
        Expense.user_id == user_id,
        Expense.description.istartswith(text, autoescape=True)
    ).order_by(Expense.date.desc(), Expense.id.desc()).first()
    if last:
        return last.category

    # Whole words only, so "gas" does not match "Las Vegas"
    words = f' {text.lower()} '
    for category, shops in KNOWN_SHOPS.items():
        if any(f' {shop} ' in words or f" {shop}'s " in words or f' {shop}s ' in words for shop in shops):
            return category
    return None


# ── Undo ──────────────────────────────────────────────────

def remember_deleted(kind, row):
    """Keep a copy of a row that is about to be deleted, in the user's session."""
    _, columns = RESTORABLE[kind]
    values     = {column: getattr(row, column) for column in columns}
    values['date'] = values['date'].isoformat()    # sessions cannot store dates
    session['deleted'] = {'kind': kind, 'values': values, 'user_id': row.user_id, 'shown': False}


def undo_message():
    """Text of the "Undo" bar. Shown on one page only, right after deleting."""
    deleted = session.get('deleted')
    if not deleted or deleted['shown']:
        return None
    session['deleted'] = {**deleted, 'shown': True}
    return f"{deleted['kind'].capitalize()} deleted."


def restore_deleted(user_id):
    """Put the last deleted row back. Returns its kind, or None if there is nothing to restore."""
    deleted = session.pop('deleted', None)
    if not deleted or deleted['user_id'] != user_id:
        return None
    model, _ = RESTORABLE[deleted['kind']]
    values   = {**deleted['values'], 'date': date.fromisoformat(deleted['values']['date'])}
    db.session.add(model(user_id=user_id, **values))
    db.session.commit()
    return deleted['kind']