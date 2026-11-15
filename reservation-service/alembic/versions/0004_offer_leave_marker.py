"""Record offered queue leaves without releasing protected capacity."""

import sqlalchemy as sa

from alembic import op

revision = "0004_offer_leave_marker"
down_revision = "0003_protected_queue_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("leave_requested_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_offers_leave_requested", "offers",
        "leave_requested_at IS NULL OR (status IN "
        "('PENDING', 'DECLINED', 'EXPIRED', 'INVALIDATED') "
        "AND ready_at IS NOT NULL AND leave_requested_at >= ready_at)",
    )
    op.execute("""
        CREATE FUNCTION preserve_offer_leave_marker() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.leave_requested_at IS NOT NULL AND
                NEW.leave_requested_at IS DISTINCT FROM OLD.leave_requested_at THEN
                RAISE EXCEPTION 'Offer leave marker must be preserved'
                    USING ERRCODE = '23514', CONSTRAINT = 'ck_offers_leave_preserved';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER trg_offers_leave_marker BEFORE UPDATE ON offers
        FOR EACH ROW EXECUTE FUNCTION preserve_offer_leave_marker();
    """)


def downgrade() -> None:
    # Do not silently discard a decision that prevents a pending claim.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM offers WHERE leave_requested_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Cannot discard recorded offer leaves';
        END IF;
    END $$;""")
    op.execute("DROP TRIGGER trg_offers_leave_marker ON offers")
    op.execute("DROP FUNCTION preserve_offer_leave_marker()")
    op.drop_constraint("ck_offers_leave_requested", "offers", type_="check")
    op.drop_column("offers", "leave_requested_at")
