"""Exact cents, starting balance, recurring pay and bills

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

# Identifiers used by Alembic
revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

# Every column that holds money: (table, column, can it be empty?)
MONEY_COLUMNS = [
    ('users',          'current_balance', True),
    ('incomes',        'amount',          False),
    ('expenses',       'amount_actual',   False),
    ('subscriptions',  'amount',          False),
    ('goals',          'target_amount',   False),
    ('goals',          'saved_amount',    True),
    ('budgets',        'planned',         False),
    ('goal_transfers', 'amount',          False),
]


def change_money_type(old, new):
    """Change the type of every money column. The amounts are kept."""
    for table, column, nullable in MONEY_COLUMNS:
        with op.batch_alter_table(table) as batch:
            batch.alter_column(column, existing_type=old, type_=new, existing_nullable=nullable)


def upgrade():
    # Float can store 0.1 as 0.1000000001. Numeric(12, 2) stores exact cents.
    change_money_type(sa.Float(), sa.Numeric(12, 2))

    # First day of the month where the balance starts
    op.add_column('users', sa.Column('balance_date', sa.Date(), nullable=True))

    # Reminder shown after an automatic pay or bill
    op.add_column('incomes',  sa.Column('reminder', sa.String(40), nullable=True))
    op.add_column('expenses', sa.Column('reminder', sa.String(40), nullable=True))

    # A transfer can stay after its goal is deleted
    with op.batch_alter_table('goal_transfers') as batch:
        batch.alter_column('goal_id', existing_type=sa.Integer(), nullable=True)

    # Pay and bills added automatically
    op.create_table(
        'recurring_items',
        sa.Column('id',         sa.Integer(),      primary_key=True),
        sa.Column('user_id',    sa.Integer(),      sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind',       sa.String(10),     nullable=False),
        sa.Column('name',       sa.String(100),    nullable=False),
        sa.Column('amount',     sa.Numeric(12, 2), nullable=False),
        sa.Column('category',   sa.String(50)),
        sa.Column('frequency',  sa.String(20),     nullable=False),
        sa.Column('next_date',  sa.Date(),         nullable=False),
        sa.Column('day',        sa.Integer(),      nullable=False),
        sa.Column('active',     sa.Boolean(),      nullable=False),
        sa.Column('created_at', sa.DateTime()),
    )


def downgrade():
    op.drop_table('recurring_items')
    # Records of deleted goals cannot exist in the older version
    op.execute('DELETE FROM goal_transfers WHERE goal_id IS NULL')
    with op.batch_alter_table('goal_transfers') as batch:
        batch.alter_column('goal_id', existing_type=sa.Integer(), nullable=False)
    op.drop_column('expenses', 'reminder')
    op.drop_column('incomes', 'reminder')
    op.drop_column('users', 'balance_date')
    change_money_type(sa.Numeric(12, 2), sa.Float())