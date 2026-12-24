"""Remember the last month budgets were prepared

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

# Identifiers used by Alembic
revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    # First day of the last month where budgets were copied (empty = never)
    op.add_column('users', sa.Column('budget_month', sa.Date(), nullable=True))


def downgrade():
    op.drop_column('users', 'budget_month')