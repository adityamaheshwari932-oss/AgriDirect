"""phase_b2_constraints_and_idempotency

Revision ID: f7a8b9c0d1e2
Revises: e6a1b2c3d4f5
Create Date: 2026-11-29 12:58:00.000000

"""
from collections.abc import Sequence
import logging

import sqlalchemy as sa

from alembic import op

logger = logging.getLogger("alembic.runtime.migration")

# revision identifiers, used by Alembic.
revision: str = "f7a8b9c0d1e2"
down_revision: str | Sequence[str] | None = "e6a1b2c3d4f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Scope orders idempotency_key per buyer and add active transport duplicate constraints."""
    op.drop_index("idx_orders_idempotency_key", table_name="orders")
    op.create_index("idx_orders_idempotency_key", "orders", ["idempotency_key"], unique=False)
    op.create_index(
        "uq_orders_buyer_idempotency_key",
        "orders",
        ["buyer_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_index(
        "uq_transport_req_order_transporter_active",
        "transport_connection_requests",
        ["order_id", "transporter_id"],
        unique=True,
        postgresql_where=sa.text(
            "order_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
        sqlite_where=sa.text(
            "order_id IS NOT NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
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
    op.create_index(
        "uq_transport_req_standalone_active",
        "transport_connection_requests",
        ["requester_id", "transporter_id"],
        unique=True,
        postgresql_where=sa.text(
            "order_id IS NULL AND offer_id IS NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
        sqlite_where=sa.text(
            "order_id IS NULL AND offer_id IS NULL AND status IN ('pending', 'transporter_accepted', 'accepted')"
        ),
    )


def downgrade() -> None:
    """Revert active transport partial unique indexes and safely downgrade orders idempotency index."""
    op.drop_index("uq_transport_req_standalone_active", table_name="transport_connection_requests")
    op.drop_index("uq_transport_req_offer_transporter_active", table_name="transport_connection_requests")
    op.drop_index("uq_transport_req_order_transporter_active", table_name="transport_connection_requests")

    op.drop_index("uq_orders_buyer_idempotency_key", table_name="orders")
    op.drop_index("idx_orders_idempotency_key", table_name="orders")

    bind = op.get_bind()
    collision_count = (
        bind.execute(
            sa.text(
                "SELECT COUNT(*) FROM ("
                "SELECT idempotency_key FROM orders "
                "WHERE idempotency_key IS NOT NULL "
                "GROUP BY idempotency_key HAVING COUNT(*) > 1"
                ") AS dup_keys"
            )
        ).scalar()
        or 0
    )
    if collision_count > 0:
        logger.warning(
            "Cross-buyer idempotency_key collisions (%s distinct key(s)) detected during downgrade; "
            "restoring idx_orders_idempotency_key as non-unique to preserve existing orders.",
            collision_count,
        )
        op.create_index("idx_orders_idempotency_key", "orders", ["idempotency_key"], unique=False)
    else:
        op.create_index("idx_orders_idempotency_key", "orders", ["idempotency_key"], unique=True)
