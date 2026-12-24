# app/models/ai_usage.py
# Two small tables that keep the AI affordable:
#   AIUsage -> how many questions each user asked this month
#   AICache -> the last tip and summary, so they are not regenerated on every visit

from app import db


class AIUsage(db.Model):
    __tablename__ = 'ai_usage'

    id        = db.Column(db.Integer, primary_key=True)
    user_id   = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    month     = db.Column(db.String(7), nullable=False)               # e.g. "2026-12"
    questions = db.Column(db.Integer,   nullable=False, default=0)    # questions asked that month

    # One row per user per month
    __table_args__ = (
        db.UniqueConstraint('user_id', 'month', name='unique_ai_usage_per_month'),
    )

    def __repr__(self):
        return f'<AIUsage user={self.user_id} {self.month}: {self.questions}>'


class AICache(db.Model):
    __tablename__ = 'ai_cache'

    id      = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    kind    = db.Column(db.String(20), nullable=False)    # "tip" or "summary"
    day     = db.Column(db.String(10), nullable=False)    # day it was written, e.g. "2026-12-23"
    content = db.Column(db.Text,       nullable=False)    # the text written by the AI

    # Only the latest tip and the latest summary are kept for each user
    __table_args__ = (
        db.UniqueConstraint('user_id', 'kind', name='unique_ai_cache_per_kind'),
    )

    def __repr__(self):
        return f'<AICache user={self.user_id} {self.kind} {self.day}>'