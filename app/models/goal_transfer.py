# app/models/goal_transfer.py
# One row each time the user sends money to a goal, or takes money out (negative amount).
# This is how the app remembers what was already used this month.

from datetime import datetime, timezone

from app import db


class GoalTransfer(db.Model):
    __tablename__ = 'goal_transfers'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    goal_id    = db.Column(db.Integer, db.ForeignKey('goals.id', ondelete='CASCADE'), nullable=True)    # empty = deleted goal
    amount     = db.Column(db.Numeric(12, 2, asdecimal=False), nullable=False)
    date       = db.Column(db.Date,    nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<GoalTransfer goal={self.goal_id} ${self.amount}>'