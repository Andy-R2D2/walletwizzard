"""Goal deadlines, record of transfers to goals, and AI tables

Revision ID: 0002
Revises: 0001
"""
import calendar
from datetime import date

from alembic import op
import sqlalchemy as sa

# Identifiers used by Alembic
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def add_months(day, months):
    """Add months to a date: Jan 31 + 1 month = Feb 28."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def upgrade():
    # Each step first checks what exists, so running it twice is harmless
    inspector = sa.inspect(op.get_bind())
    tables    = inspector.get_table_names()

    # AI tables: you may already have created them during Phase 1
    if 'ai_usage' not in tables:
        op.create_table(
            'ai_usage',
            sa.Column('id',        sa.Integer(), primary_key=True),
            sa.Column('user_id',   sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('month',     sa.String(7), nullable=False),
            sa.Column('questions', sa.Integer(), nullable=False),
            sa.UniqueConstraint('user_id', 'month', name='unique_ai_usage_per_month'),
        )
    if 'ai_cache' not in tables:
        op.create_table(
            'ai_cache',
            sa.Column('id',      sa.Integer(),  primary_key=True),
            sa.Column('user_id', sa.Integer(),  sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('kind',    sa.String(20), nullable=False),
            sa.Column('day',     sa.String(10), nullable=False),
            sa.Column('content', sa.Text(),     nullable=False),
            sa.UniqueConstraint('user_id', 'kind', name='unique_ai_cache_per_kind'),
        )

    # Record of the money sent to goals
    if 'goal_transfers' not in tables:
        op.create_table(
            'goal_transfers',
            sa.Column('id',         sa.Integer(), primary_key=True),
            sa.Column('user_id',    sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('goal_id',    sa.Integer(), sa.ForeignKey('goals.id', ondelete='CASCADE'), nullable=False),
            sa.Column('amount',     sa.Float(),   nullable=False),
            sa.Column('date',       sa.Date(),    nullable=False),
            sa.Column('created_at', sa.DateTime()),
        )

    # Deadline of each goal
    if 'deadline' not in [column['name'] for column in inspector.get_columns('goals')]:
        op.add_column('goals', sa.Column('deadline', sa.Date(), nullable=True))

    # Existing goals: deadline = creation date + number of months chosen back then
    goals = sa.table(
        'goals',
        sa.column('id', sa.Integer), sa.column('created_at', sa.DateTime),
        sa.column('target_months', sa.Integer), sa.column('deadline', sa.Date),
    )
    connection = op.get_bind()
    for goal in connection.execute(sa.select(goals).where(goals.c.deadline.is_(None))).fetchall():
        start = goal.created_at.date() if goal.created_at else date.today()
        # Very large values are limited to 30 years
        deadline = add_months(start, min(goal.target_months or 12, 360))
        connection.execute(goals.update().where(goals.c.id == goal.id).values(deadline=deadline))


def downgrade():
    op.drop_column('goals', 'deadline')
    op.drop_table('goal_transfers')
    op.drop_table('ai_cache')
    op.drop_table('ai_usage')