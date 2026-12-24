from app import db
from datetime import datetime, timezone


class Goal(db.Model):
    __tablename__ = 'goals'

    id               = db.Column(db.Integer, primary_key=True)
    user_id          = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name             = db.Column(db.String(100), nullable=False)
    target_amount    = db.Column(db.Numeric(12, 2, asdecimal=False), nullable=False)
    saved_amount     = db.Column(db.Numeric(12, 2, asdecimal=False), default=0.0)
    deadline         = db.Column(db.Date,        nullable=True)   # date the user wants to reach the goal
    achieved         = db.Column(db.Boolean,     default=False)
    created_at       = db.Column(db.DateTime,    default=lambda: datetime.now(timezone.utc))

    # Older columns, kept so no data is lost. The app now uses "deadline" instead.
    target_months    = db.Column(db.Integer,     nullable=False)
    estimated_months = db.Column(db.Integer,     nullable=True)
    allocation_pct   = db.Column(db.Float,       default=0.0)

    # When a goal is deleted, its transfers stay (without a goal) so past totals never change
    transfers = db.relationship('GoalTransfer', backref='goal', lazy=True)

    @property
    def remaining(self):
        """Money still missing to reach the target."""
        return max(0.0, round(self.target_amount - self.saved_amount, 2))

    @property
    def progress_pct(self):
        if self.target_amount == 0:
            return 100.0
        return round(min(100.0, (self.saved_amount / self.target_amount) * 100), 1)

    def __repr__(self):
        return f'<Goal {self.name} ${self.target_amount}>'