from app import db, login_manager
from flask_login import UserMixin
from datetime import datetime, timezone


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


class User(db.Model, UserMixin):
    __tablename__ = 'users'

    id               = db.Column(db.Integer, primary_key=True)
    username         = db.Column(db.String(80),  unique=True, nullable=False)
    email            = db.Column(db.String(120), unique=True, nullable=False)
    password_hash    = db.Column(db.String(255), nullable=False)
    created_at       = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # Starting balance, set on the "My balance" page
    # balance_date:    first day of the month where the balance starts (empty = never set)
    # current_balance: money the user had on that day
    balance_date     = db.Column(db.Date, nullable=True)
    start_from_zero  = db.Column(db.Boolean, default=True)
    current_balance  = db.Column(db.Numeric(12, 2, asdecimal=False), default=0.0)

    # First day of the last month where the budgets were copied (see money.py)
    budget_month     = db.Column(db.Date, nullable=True)

    # Relationships
    incomes       = db.relationship('Income',       backref='user', lazy=True, cascade='all, delete-orphan')
    expenses      = db.relationship('Expense',      backref='user', lazy=True, cascade='all, delete-orphan')
    subscriptions = db.relationship('Subscription', backref='user', lazy=True, cascade='all, delete-orphan')
    goals         = db.relationship('Goal',         backref='user', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<User {self.username}>'
