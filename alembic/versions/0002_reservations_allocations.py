"""Create reservations and resource_allocations

Revision ID: 0002_reservations_allocations
Revises: 0003_resource_catalog

Autogenerate note: the exclusion constraint below is invisible to it; if a
future autogenerate ever emits a drop for index/constraint
'ex_resource_allocations_no_overlap', delete that line before merging.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_reservations_allocations"
down_revision: Union[str, Sequence[str], None] = "0003_resource_catalog"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMPTZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    # Shared touch trigger for tables with updated_at; CREATE OR REPLACE keeps
    # this migration safe to run alongside others that define it.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END $$;
        """
    )

    op.create_table(
        "reservations",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger,
            sa.ForeignKey("users.id", ondelete="RESTRICT", name="fk_reservations_user_id"),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            sa.BigInteger,
            sa.ForeignKey(
                "resources.id", ondelete="RESTRICT", name="fk_reservations_resource_id"
            ),
            nullable=False,
        ),
        sa.Column("start_time", TIMESTAMPTZ, nullable=False),
        sa.Column("end_time", TIMESTAMPTZ, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="CONFIRMED"),
        sa.Column("checkin_deadline", TIMESTAMPTZ, nullable=True),
        # FK to offers(id) added by the Sprint-2 offers migration.
        sa.Column("offer_id", sa.BigInteger, nullable=True, unique=True),
        sa.Column("cancelled_at", TIMESTAMPTZ, nullable=True),
        sa.Column("no_show_at", TIMESTAMPTZ, nullable=True),
        sa.Column("released_at", TIMESTAMPTZ, nullable=True),
        sa.Column("completed_at", TIMESTAMPTZ, nullable=True),
        sa.Column("created_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("end_time > start_time", name="ck_reservations_time_order"),
        sa.CheckConstraint("isfinite(start_time) AND isfinite(end_time)",
                           name="ck_reservations_finite_times"),
        sa.CheckConstraint("status <> 'CANCELLED' OR cancelled_at IS NOT NULL",
                           name="ck_reservations_cancelled_at"),
        sa.CheckConstraint("status <> 'NO_SHOW' OR no_show_at IS NOT NULL",
                           name="ck_reservations_no_show_at"),
        sa.CheckConstraint("status <> 'COMPLETED' OR completed_at IS NOT NULL",
                           name="ck_reservations_completed_at"),
        sa.UniqueConstraint("id", "resource_id", "start_time", "end_time",
                            name="uq_reservations_allocation_target"),
        sa.CheckConstraint(
            "status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE', 'COMPLETED', "
            "'CANCELLED', 'NO_SHOW', 'EXPIRED')",
            name="ck_reservations_status",
        ),
    )
    op.create_index("ix_reservations_resource_start", "reservations", ["resource_id", "start_time"])
    op.create_index("ix_reservations_user_start", "reservations", ["user_id", "start_time"])
    op.create_index(
        "ix_reservations_checkin_deadline_pending",
        "reservations",
        ["checkin_deadline"],
        postgresql_where=sa.text("status IN ('CONFIRMED', 'AWAITING_CHECKIN')"),
    )
    op.create_index(
        "ix_reservations_user_no_show",
        "reservations",
        ["user_id", "no_show_at"],
        postgresql_where=sa.text("no_show_at IS NOT NULL"),
    )
    op.execute(
        """
        CREATE TRIGGER trg_reservations_updated_at
        BEFORE UPDATE ON reservations
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.create_table(
        "resource_allocations",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column(
            "resource_id",
            sa.BigInteger,
            sa.ForeignKey(
                "resources.id", ondelete="RESTRICT", name="fk_resource_allocations_resource_id"
            ),
            nullable=False,
        ),
        sa.Column("start_time", TIMESTAMPTZ, nullable=False),
        sa.Column("end_time", TIMESTAMPTZ, nullable=False),
        sa.Column(
            "reservation_id",
            sa.BigInteger,
            nullable=True,
            unique=True,
        ),
        # FK to offers(id) added by the Sprint-2 offers migration.
        sa.Column("offer_id", sa.BigInteger, nullable=True, unique=True),
        sa.Column("released_at", TIMESTAMPTZ, nullable=True),
        sa.Column("created_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["reservation_id", "resource_id", "start_time", "end_time"],
            ["reservations.id", "reservations.resource_id",
             "reservations.start_time", "reservations.end_time"],
            name="fk_resource_allocations_reservation", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("isfinite(start_time) AND isfinite(end_time)",
                           name="ck_resource_allocations_finite_times"),
        sa.CheckConstraint(
            "end_time > start_time", name="ck_resource_allocations_time_order"
        ),
        sa.CheckConstraint(
            "num_nonnulls(reservation_id, offer_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
    # The constraint that makes double booking impossible; adjacent [start, end)
    # intervals are allowed, released rows stop blocking.
    op.execute(
        """
        ALTER TABLE resource_allocations
        ADD CONSTRAINT ex_resource_allocations_no_overlap
        EXCLUDE USING gist (
            resource_id WITH =,
            tstzrange(start_time, end_time, '[)') WITH &&
        )
        WHERE (released_at IS NULL);
        """
    )
    op.execute("""
        CREATE FUNCTION set_reservation_lifecycle() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.no_show_at IS NOT NULL AND NEW.no_show_at IS DISTINCT FROM OLD.no_show_at THEN
                    RAISE EXCEPTION 'no_show_at must be preserved'
                        USING ERRCODE = '23514', CONSTRAINT = 'ck_reservations_no_show_preserved';
                END IF;
            END IF;
            IF NEW.offer_id IS NULL AND EXISTS (
                SELECT 1 FROM resources WHERE id = NEW.resource_id AND kind = 'ROOM'
            ) THEN
                NEW.checkin_deadline := NEW.start_time + interval '15 minutes';
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("CREATE TRIGGER trg_reservations_lifecycle BEFORE INSERT OR UPDATE ON reservations "
               "FOR EACH ROW EXECUTE FUNCTION set_reservation_lifecycle()")
    # Deferred checks allow a booking and its allocation, or cancellation and
    # release, to be written in either order within one transaction.
    op.execute("""
        CREATE FUNCTION check_reservation_allocation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            affected bigint[];
            reservation_key bigint;
            reservation_status varchar(20);
            claim_count bigint;
        BEGIN
            IF TG_TABLE_NAME = 'reservations' THEN
                IF TG_OP = 'INSERT' THEN affected := ARRAY[NEW.id];
                ELSIF TG_OP = 'DELETE' THEN affected := ARRAY[OLD.id];
                ELSE affected := ARRAY[OLD.id, NEW.id]; END IF;
            ELSE
                IF TG_OP = 'INSERT' THEN affected := ARRAY[NEW.reservation_id];
                ELSIF TG_OP = 'DELETE' THEN affected := ARRAY[OLD.reservation_id];
                ELSE affected := ARRAY[OLD.reservation_id, NEW.reservation_id]; END IF;
            END IF;
            FOR reservation_key IN
                SELECT DISTINCT key FROM unnest(affected) AS key WHERE key IS NOT NULL ORDER BY key
            LOOP
                SELECT status INTO reservation_status FROM reservations
                    WHERE id = reservation_key FOR UPDATE;
                IF NOT FOUND THEN CONTINUE; END IF;
                SELECT count(*) INTO claim_count FROM resource_allocations
                    WHERE reservation_id = reservation_key AND released_at IS NULL;
                IF (reservation_status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE')
                    AND claim_count <> 1)
                    OR (reservation_status NOT IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE')
                    AND claim_count <> 0) THEN
                    RAISE EXCEPTION 'Reservation % has invalid allocation state', reservation_key
                        USING ERRCODE = '23514', CONSTRAINT = 'ck_reservations_allocation_state';
                END IF;
            END LOOP;
            RETURN NULL;
        END $$;
    """)
    for table in ("reservations", "resource_allocations"):
        op.execute(f"CREATE CONSTRAINT TRIGGER trg_{table}_allocation_state "
                   f"AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   "DEFERRABLE INITIALLY DEFERRED "
                   "FOR EACH ROW EXECUTE FUNCTION check_reservation_allocation()")


def downgrade() -> None:
    op.drop_table("resource_allocations")
    op.execute("DROP TRIGGER IF EXISTS trg_reservations_updated_at ON reservations")
    op.drop_table("reservations")
    op.execute("DROP FUNCTION check_reservation_allocation()")
    op.execute("DROP FUNCTION set_reservation_lifecycle()")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
    # btree_gist is left installed: shared extension, other tables may use it.
