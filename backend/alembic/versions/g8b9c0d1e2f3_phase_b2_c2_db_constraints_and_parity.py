"""phase_b2_c2_db_constraints_and_parity

Revision ID: g8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-11-30 01:05:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "g8b9c0d1e2f3"
down_revision: str | Sequence[str] | None = "f7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enforce offer/order transport overlap and single-approved partial unique indexes."""
    # Backfill offer_id on order-scoped transport requests where source_offer_id exists
    op.execute(
        sa.text(
            "UPDATE transport_connection_requests "
            "SET offer_id = ("
            "  SELECT orders.source_offer_id FROM orders "
            "  WHERE orders.id = transport_connection_requests.order_id"
            ") "
            "WHERE transport_connection_requests.order_id IS NOT NULL "
            "AND transport_connection_requests.offer_id IS NULL "
            "AND EXISTS ("
            "  SELECT 1 FROM orders "
            "  WHERE orders.id = transport_connection_requests.order_id "
            "  AND orders.source_offer_id IS NOT NULL"
            ")"
        )
    )

    op.drop_index(
        "uq_transport_req_offer_transporter_active",
        table_name="transport_connection_requests",
    )
    op.create_index(
        "uq_transport_req_offer_transporter_active",
        "transport_connection_requests",
        ["offer_id", "transporter_id"],
        unique=True,
        postgresql_where=sa.text(
            "offer_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted', 'counterparty_approved', 'approved')"
        ),
        sqlite_where=sa.text(
            "offer_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted', 'counterparty_approved', 'approved')"
        ),
    )
    op.create_index(
        "uq_transport_req_offer_single_approved",
        "transport_connection_requests",
        ["offer_id"],
        unique=True,
        postgresql_where=sa.text(
            "offer_id IS NOT NULL AND status IN ('counterparty_approved', 'approved')"
        ),
        sqlite_where=sa.text(
            "offer_id IS NOT NULL AND status IN ('counterparty_approved', 'approved')"
        ),
    )
    op.create_index(
        "uq_transport_req_order_single_approved",
        "transport_connection_requests",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text(
            "order_id IS NOT NULL AND status IN ('counterparty_approved', 'approved')"
        ),
        sqlite_where=sa.text(
            "order_id IS NOT NULL AND status IN ('counterparty_approved', 'approved')"
        ),
    )


def downgrade() -> None:
    """Revert B2-C2 transport overlap/single-approval indexes cleanly."""
    op.drop_index(
        "uq_transport_req_order_single_approved",
        table_name="transport_connection_requests",
    )
    op.drop_index(
        "uq_transport_req_offer_single_approved",
        table_name="transport_connection_requests",
    )
    op.drop_index(
        "uq_transport_req_offer_transporter_active",
        table_name="transport_connection_requests",
    )
    op.create_index(
        "uq_transport_req_offer_transporter_active",
        "transport_connection_requests",
        ["offer_id", "transporter_id"],
        unique=True,
        postgresql_where=sa.text(
            "order_id IS NULL AND offer_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
        sqlite_where=sa.text(
            "order_id IS NULL AND offer_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
    )
