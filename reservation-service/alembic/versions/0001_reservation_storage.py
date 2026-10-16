"""Create service-owned reservation storage without backend table dependencies.

Revision ID: 0001_reservation_storage
Revises: None
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_reservation_storage"
down_revision = None
branch_labels = None
depends_on = None

TIMESTAMPTZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    """Create both tables, their indexes, and their database integrity rules."""
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public")
    _create_reservations()
    _create_allocations()
    _create_triggers()


def _create_reservations() -> None:
    """Store booking history while retaining existing column and constraint names."""
    op.create_table(
        "reservations",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("user_id", sa.BigInteger, nullable=False),
        sa.Column("resource_id", sa.BigInteger, nullable=False),
        sa.Column("start_time", TIMESTAMPTZ, nullable=False),
        sa.Column("end_time", TIMESTAMPTZ, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="CONFIRMED"),
        # Booking logic supplies room deadlines after consulting the resource API.
        sa.Column("checkin_deadline", TIMESTAMPTZ, nullable=True),
        sa.Column("offer_id", sa.BigInteger, nullable=True, unique=True),
        sa.Column("cancelled_at", TIMESTAMPTZ, nullable=True),
        sa.Column("no_show_at", TIMESTAMPTZ, nullable=True),
        sa.Column("released_at", TIMESTAMPTZ, nullable=True),
        sa.Column("completed_at", TIMESTAMPTZ, nullable=True),
        sa.Column("created_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("end_time > start_time", name="ck_reservations_time_order"),
        sa.CheckConstraint(
            "isfinite(start_time) AND isfinite(end_time)",
            name="ck_reservations_finite_times",
        ),
        sa.CheckConstraint(
            "status <> 'CANCELLED' OR cancelled_at IS NOT NULL",
            name="ck_reservations_cancelled_at",
        ),
        sa.CheckConstraint(
            "status <> 'NO_SHOW' OR no_show_at IS NOT NULL",
            name="ck_reservations_no_show_at",
        ),
        sa.CheckConstraint(
            "status <> 'COMPLETED' OR completed_at IS NOT NULL",
            name="ck_reservations_completed_at",
        ),
        sa.CheckConstraint(
            "status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE', 'COMPLETED', "
            "'CANCELLED', 'NO_SHOW', 'EXPIRED')",
            name="ck_reservations_status",
        ),
        sa.UniqueConstraint(
            "id", "resource_id", "start_time", "end_time",
            name="uq_reservations_allocation_target",
        ),
    )
    op.create_index("ix_reservations_resource_start", "reservations", ["resource_id", "start_time"])
    op.create_index("ix_reservations_user_start", "reservations", ["user_id", "start_time"])
    op.create_index(
        "ix_reservations_checkin_deadline_pending", "reservations", ["checkin_deadline"],
        postgresql_where=sa.text("status IN ('CONFIRMED', 'AWAITING_CHECKIN')"),
    )
    op.create_index(
        "ix_reservations_user_no_show", "reservations", ["user_id", "no_show_at"],
        postgresql_where=sa.text("no_show_at IS NOT NULL"),
    )


def _create_allocations() -> None:
    """Claim capacity and prevent overlapping unreleased time intervals."""
    op.create_table(
        "resource_allocations",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("resource_id", sa.BigInteger, nullable=False),
        sa.Column("start_time", TIMESTAMPTZ, nullable=False),
        sa.Column("end_time", TIMESTAMPTZ, nullable=False),
        sa.Column("reservation_id", sa.BigInteger, nullable=True, unique=True),
        sa.Column("offer_id", sa.BigInteger, nullable=True, unique=True),
        sa.Column("released_at", TIMESTAMPTZ, nullable=True),
        sa.Column("created_at", TIMESTAMPTZ, nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["reservation_id", "resource_id", "start_time", "end_time"],
            [
                "reservations.id", "reservations.resource_id",
                "reservations.start_time", "reservations.end_time",
            ],
            name="fk_resource_allocations_reservation", ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "end_time > start_time", name="ck_resource_allocations_time_order",
        ),
        sa.CheckConstraint(
            "isfinite(start_time) AND isfinite(end_time)",
            name="ck_resource_allocations_finite_times",
        ),
        sa.CheckConstraint(
            "num_nonnulls(reservation_id, offer_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
    # [start, end) allows a new booking to begin exactly when another ends.
    op.execute("""
        ALTER TABLE resource_allocations
        ADD CONSTRAINT ex_resource_allocations_no_overlap
        EXCLUDE USING gist (
            resource_id WITH =,
            tstzrange(start_time, end_time, '[)') WITH &&
        ) WHERE (released_at IS NULL);
    """)


def _create_triggers() -> None:
    """Preserve timestamps and check reservation/allocation state at commit time."""
    op.execute("""
        CREATE FUNCTION set_reservation_lifecycle() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.no_show_at IS NOT NULL
                AND NEW.no_show_at IS DISTINCT FROM OLD.no_show_at THEN
                RAISE EXCEPTION 'no_show_at must be preserved'
                    USING ERRCODE = '23514', CONSTRAINT = 'ck_reservations_no_show_preserved';
            END IF;
            NEW.updated_at := now();
            RETURN NEW;
        END $$;
        CREATE TRIGGER trg_reservations_lifecycle BEFORE UPDATE ON reservations
        FOR EACH ROW EXECUTE FUNCTION set_reservation_lifecycle();
    """)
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
    # Deferred checks let callers update both records within one transaction.
    for table in ("reservations", "resource_allocations"):
        op.execute(f"""
            CREATE CONSTRAINT TRIGGER trg_{table}_allocation_state
            AFTER INSERT OR UPDATE OR DELETE ON {table}
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION check_reservation_allocation();
        """)


def downgrade() -> None:
    """Remove the service tables and their trigger functions in dependency order."""
    op.drop_table("resource_allocations")
    op.drop_table("reservations")
    op.execute("DROP FUNCTION check_reservation_allocation()")
    op.execute("DROP FUNCTION set_reservation_lifecycle()")
    # Keep btree_gist: another schema may also use the extension.
