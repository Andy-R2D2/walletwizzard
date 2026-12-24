from app import db
from datetime import datetime, timezone


class Income(db.Model):
    __tablename__ = 'incomes'

    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    source      = db.Column(db.String(100), nullable=False)   # e.g. "Payroll", "Freelance"
    amount      = db.Column(db.Numeric(12, 2, asdecimal=False), nullable=False)
    date        = db.Column(db.Date,        nullable=False, default=lambda: datetime.now(timezone.utc).date())
    description = db.Column(db.String(255), nullable=True)
    created_at  = db.Column(db.DateTime,   default=lambda: datetime.now(timezone.utc))

    # Set when the app added this entry by itself, e.g. "for these 2 weeks".
    # A reminder is shown until the user confirms or edits it. Empty = no reminder.
    reminder    = db.Column(db.String(40),  nullable=True)

    def __repr__(self):
        return f'<Income {self.source} ${self.amount}>'
