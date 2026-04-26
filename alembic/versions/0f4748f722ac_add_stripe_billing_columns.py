"""add_stripe_billing_columns

Revision ID: 0f4748f722ac
Revises: e5f6a7b8c9d0
Create Date: 2026-04-26 00:28:54.408519

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0f4748f722ac'
down_revision: Union[str, None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tiers", sa.Column("stripe_price_id_onetime", sa.Text(), nullable=True))
    op.add_column("tiers", sa.Column("stripe_price_id_recurring", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("mode", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("stripe_customer_id", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("stripe_subscription_id", sa.Text(), nullable=True))
    op.create_unique_constraint(
        "uq_subscriptions_stripe_subscription_id",
        "subscriptions",
        ["stripe_subscription_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_subscriptions_stripe_subscription_id", "subscriptions", type_="unique"
    )
    op.drop_column("subscriptions", "stripe_subscription_id")
    op.drop_column("subscriptions", "stripe_customer_id")
    op.drop_column("subscriptions", "mode")
    op.drop_column("tiers", "stripe_price_id_recurring")
    op.drop_column("tiers", "stripe_price_id_onetime")
