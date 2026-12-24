"""First tables of WalletWizzard

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

# Identifiers used by Alembic
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Only runs on a brand new database.
    # Existing databases are marked as "already at 0001" with "flask db stamp".
    op.create_table(
        'users',
        sa.Column('id',              sa.Integer(),     primary_key=True),
        sa.Column('username',        sa.String(80),    nullable=False, unique=True),
        sa.Column('email',           sa.String(120),   nullable=False, unique=True),
        sa.Column('password_hash',   sa.String(255),   nullable=False),
        sa.Column('created_at',      sa.DateTime()),
        sa.Column('start_from_zero', sa.Boolean()),
        sa.Column('current_balance', sa.Float()),
    )
    op.create_table(
        'incomes',
        sa.Column('id',          sa.Integer(),   primary_key=True),
        sa.Column('user_id',     sa.Integer(),   sa.ForeignKey('users.id'), nullable=False),
        sa.Column('source',      sa.String(100), nullable=False),
        sa.Column('amount',      sa.Float(),     nullable=False),
        sa.Column('date',        sa.Date(),      nullable=False),
        sa.Column('description', sa.String(255)),
        sa.Column('created_at',  sa.DateTime()),
    )
    op.create_table(
        'expenses',
        sa.Column('id',            sa.Integer(),   primary_key=True),
        sa.Column('user_id',       sa.Integer(),   sa.ForeignKey('users.id'), nullable=False),
        sa.Column('category',      sa.String(50),  nullable=False),
        sa.Column('description',   sa.String(255)),
        sa.Column('amount_actual', sa.Float(),     nullable=False),
        sa.Column('date',          sa.Date(),      nullable=False),
        sa.Column('created_at',    sa.DateTime()),
    )
    op.create_table(
        'subscriptions',
        sa.Column('id',         sa.Integer(),   primary_key=True),
        sa.Column('user_id',    sa.Integer(),   sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name',       sa.String(100), nullable=False),
        sa.Column('amount',     sa.Float(),     nullable=False),
        sa.Column('billing',    sa.String(20)),
        sa.Column('active',     sa.Boolean()),
        sa.Column('created_at', sa.DateTime()),
    )
    op.create_table(
        'goals',
        sa.Column('id',               sa.Integer(),   primary_key=True),
        sa.Column('user_id',          sa.Integer(),   sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name',             sa.String(100), nullable=False),
        sa.Column('target_amount',    sa.Float(),     nullable=False),
        sa.Column('saved_amount',     sa.Float()),
        sa.Column('target_months',    sa.Integer(),   nullable=False),
        sa.Column('estimated_months', sa.Integer()),
        sa.Column('allocation_pct',   sa.Float()),
        sa.Column('achieved',         sa.Boolean()),
        sa.Column('created_at',       sa.DateTime()),
    )
    op.create_table(
        'budgets',
        sa.Column('id',         sa.Integer(),  primary_key=True),
        sa.Column('user_id',    sa.Integer(),  sa.ForeignKey('users.id'), nullable=False),
        sa.Column('category',   sa.String(50), nullable=False),
        sa.Column('planned',    sa.Float(),    nullable=False),
        sa.Column('month',      sa.Integer(),  nullable=False),
        sa.Column('year',       sa.Integer(),  nullable=False),
        sa.Column('created_at', sa.DateTime()),
        sa.UniqueConstraint('user_id', 'category', 'month', 'year', name='unique_budget_per_category_month'),
    )


def downgrade():
    # Remove the tables in reverse order, because they point to "users"
    for table in ('budgets', 'goals', 'subscriptions', 'expenses', 'incomes', 'users'):
        op.drop_table(table)