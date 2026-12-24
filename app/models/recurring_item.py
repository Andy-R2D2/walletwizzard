# app/models/recurring_item.py
# Pay and bills that come back regularly, such as a salary or the rent.
# The app adds them by itself on the right day.

from datetime import datetime, timezone

from app import db

# Value saved in the database -> text shown to the user
FREQUENCIES = {
    'biweekly':      'Every two weeks',
    'weekly':        'Every week',
    'twice_monthly': 'Twice a month (15th and last day)',
    'monthly':       'Every month',
}


class RecurringItem(db.Model):
    __tablename__ = 'recurring_items'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    kind       = db.Column(db.String(10),  nullable=False)    # "income" or "bill"
    name       = db.Column(db.String(100), nullable=False)    # e.g. "Payroll", "Rent"
    amount     = db.Column(db.Numeric(12, 2, asdecimal=False), nullable=False)
    category   = db.Column(db.String(50),  nullable=True)     # expense category, for bills only
    frequency  = db.Column(db.String(20),  nullable=False)    # one of FREQUENCIES
    next_date  = db.Column(db.Date,        nullable=False)    # next time it will be added
    day        = db.Column(db.Integer,     nullable=False)    # chosen day, so "the 31st" survives February
    active     = db.Column(db.Boolean,     nullable=False, default=True)
    created_at = db.Column(db.DateTime,    default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<RecurringItem {self.kind} {self.name} ${self.amount}>'