"""Add durable queue processing and protected offers.

Revision ID: 0003_protected_queue_storage
Revises: 0002_checkin_storage
"""

from alembic import op

revision = "0003_protected_queue_storage"
down_revision = "0002_checkin_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
CREATE TABLE queue_processing_operations (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	source_reservation_id BIGINT NOT NULL, 
	release_reason VARCHAR(20) NOT NULL, 
	resource_id BIGINT NOT NULL, 
	queue_start TIMESTAMP WITH TIME ZONE NOT NULL, 
	queue_end TIMESTAMP WITH TIME ZONE NOT NULL, 
	protected_start TIMESTAMP WITH TIME ZONE, 
	protected_end TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(20) DEFAULT 'PROCESSING' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	close_reason VARCHAR(32), 
	PRIMARY KEY (id), 
	CONSTRAINT fk_queue_processing_source FOREIGN KEY(source_reservation_id) REFERENCES reservations (id) ON DELETE RESTRICT, 
	CONSTRAINT uq_queue_processing_source UNIQUE (source_reservation_id), 
	CONSTRAINT uq_queue_processing_allocation_target UNIQUE (id, resource_id, protected_start, protected_end), 
	CONSTRAINT ck_queue_processing_release_reason CHECK (release_reason IN ('CANCELLATION', 'NO_SHOW')), 
	CONSTRAINT ck_queue_processing_queue_times CHECK (queue_end > queue_start AND isfinite(queue_start) AND isfinite(queue_end)), 
	CONSTRAINT ck_queue_processing_protected_times CHECK ((protected_start IS NULL AND protected_end IS NULL AND status = 'CLOSED' AND close_reason IN ('INTERVAL_ENDED', 'INSUFFICIENT_TIME')) OR (protected_start IS NOT NULL AND protected_end IS NOT NULL AND isfinite(protected_start) AND isfinite(protected_end) AND protected_start >= queue_start AND protected_end = queue_end AND protected_end > protected_start)), 
	CONSTRAINT ck_queue_processing_status CHECK (status IN ('PROCESSING', 'AWAITING_ACK', 'COMPLETED', 'CLOSED')), 
	CONSTRAINT ck_queue_processing_finish CHECK ((status IN ('PROCESSING', 'AWAITING_ACK') AND finished_at IS NULL AND close_reason IS NULL) OR (status = 'COMPLETED' AND finished_at IS NOT NULL AND close_reason IS NULL) OR (status = 'CLOSED' AND finished_at IS NOT NULL AND close_reason IS NOT NULL AND close_reason IN ('QUEUE_EXHAUSTED', 'INTERVAL_ENDED', 'INSUFFICIENT_TIME', 'RESOURCE_INELIGIBLE')))
);

CREATE INDEX ix_queue_processing_unfinished ON queue_processing_operations (created_at) WHERE status IN ('PROCESSING', 'AWAITING_ACK');

CREATE TABLE queue_selection_attempts (
	operation_id UUID NOT NULL, 
	queue_processing_id BIGINT NOT NULL, 
	attempt_number INTEGER NOT NULL, 
	excluded_entry_ids BIGINT[] DEFAULT '{}'::bigint[] NOT NULL, 
	status VARCHAR(20) DEFAULT 'PREPARED' NOT NULL, 
	selected_entry_id BIGINT, 
	selected_user_id BIGINT, 
	result_code VARCHAR(64), 
	reconciliation_status VARCHAR(16) DEFAULT 'NONE' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (operation_id), 
	CONSTRAINT fk_queue_selection_processing FOREIGN KEY(queue_processing_id) REFERENCES queue_processing_operations (id) ON DELETE RESTRICT, 
	CONSTRAINT uq_queue_selection_number UNIQUE (queue_processing_id, attempt_number), 
	CONSTRAINT uq_queue_selection_offer_target UNIQUE (operation_id, selected_entry_id, selected_user_id), 
	CONSTRAINT ck_queue_selection_number CHECK (attempt_number > 0), 
	CONSTRAINT ck_queue_selection_status CHECK (status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED', 'ACKNOWLEDGED', 'SKIPPED', 'EMPTY', 'CONFLICT', 'CLOSED')), 
	CONSTRAINT ck_queue_selection_candidate CHECK (num_nonnulls(selected_entry_id, selected_user_id) IN (0, 2) AND (selected_entry_id IS NULL OR (selected_entry_id > 0 AND selected_user_id > 0)) AND (status NOT IN ('PREPARED', 'EMPTY') OR selected_entry_id IS NULL) AND (status NOT IN ('SELECTED', 'OFFER_SAVED', 'ACKNOWLEDGED', 'SKIPPED') OR selected_entry_id IS NOT NULL)), 
	CONSTRAINT ck_queue_selection_reconciliation CHECK (reconciliation_status IN ('NONE', 'REQUIRED', 'DONE')), 
	CONSTRAINT ck_queue_selection_finish CHECK ((status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED') AND finished_at IS NULL) OR (status IN ('ACKNOWLEDGED', 'SKIPPED', 'EMPTY', 'CONFLICT', 'CLOSED') AND finished_at IS NOT NULL))
);

CREATE INDEX ix_queue_selection_reconciliation ON queue_selection_attempts (updated_at) WHERE reconciliation_status = 'REQUIRED';

CREATE UNIQUE INDEX uq_queue_selection_unfinished ON queue_selection_attempts (queue_processing_id) WHERE status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED');

CREATE TABLE offers (
	id BIGINT GENERATED ALWAYS AS IDENTITY, 
	selection_operation_id UUID NOT NULL, 
	waitlist_entry_id BIGINT NOT NULL, 
	user_id BIGINT NOT NULL, 
	resource_id BIGINT NOT NULL, 
	queue_start TIMESTAMP WITH TIME ZONE NOT NULL, 
	queue_end TIMESTAMP WITH TIME ZONE NOT NULL, 
	start_time TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_time TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(20) DEFAULT 'AWAITING_ACK' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	acknowledged_at TIMESTAMP WITH TIME ZONE, 
	ready_at TIMESTAMP WITH TIME ZONE, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	claimed_at TIMESTAMP WITH TIME ZONE, 
	closed_at TIMESTAMP WITH TIME ZONE, 
	close_reason VARCHAR(32), 
	PRIMARY KEY (id), 
	CONSTRAINT fk_offers_selection_candidate FOREIGN KEY(selection_operation_id, waitlist_entry_id, user_id) REFERENCES queue_selection_attempts (operation_id, selected_entry_id, selected_user_id) ON DELETE RESTRICT, 
	CONSTRAINT uq_offers_selection UNIQUE (selection_operation_id), 
	CONSTRAINT uq_offers_allocation_target UNIQUE (id, resource_id, start_time, end_time), 
	CONSTRAINT ck_offers_times CHECK (queue_end > queue_start AND isfinite(queue_start) AND isfinite(queue_end) AND isfinite(start_time) AND isfinite(end_time) AND start_time >= queue_start AND end_time = queue_end AND end_time > start_time), 
	CONSTRAINT ck_offers_status CHECK (status IN ('AWAITING_ACK', 'PENDING', 'CLAIMED', 'DECLINED', 'EXPIRED', 'INVALIDATED')), 
	CONSTRAINT ck_offers_readiness CHECK ((ready_at IS NULL AND expires_at IS NULL AND status IN ('AWAITING_ACK', 'INVALIDATED')) OR (ready_at IS NOT NULL AND expires_at IS NOT NULL AND acknowledged_at IS NOT NULL AND acknowledged_at <= ready_at AND ready_at >= created_at AND expires_at > ready_at AND expires_at <= end_time AND status <> 'AWAITING_ACK')), 
	CONSTRAINT ck_offers_claimed_at CHECK ((status = 'CLAIMED' AND claimed_at IS NOT NULL AND claimed_at >= ready_at AND claimed_at < expires_at) OR (status <> 'CLAIMED' AND claimed_at IS NULL)), 
	CONSTRAINT ck_offers_closure CHECK ((status IN ('AWAITING_ACK', 'PENDING', 'CLAIMED') AND closed_at IS NULL AND close_reason IS NULL) OR (status IN ('DECLINED', 'EXPIRED', 'INVALIDATED') AND closed_at IS NOT NULL AND close_reason IS NOT NULL AND closed_at >= created_at)), 
	CONSTRAINT ck_offers_close_reason CHECK (close_reason IS NULL OR (status = 'DECLINED' AND close_reason = 'RECIPIENT_DECLINED') OR (status = 'EXPIRED' AND close_reason = 'TTL_ELAPSED') OR (status = 'INVALIDATED' AND close_reason IN ('INTERVAL_ENDED', 'INSUFFICIENT_TIME', 'WAITLIST_ENTRY_NOT_ACTIVE', 'OPERATION_CONFLICT', 'ACCOUNT_INELIGIBLE', 'RESOURCE_INELIGIBLE', 'CAP_REACHED')))
);

CREATE INDEX ix_offers_pending_expiry ON offers (expires_at) WHERE status = 'PENDING';

CREATE INDEX ix_offers_user_status ON offers (user_id, status);

CREATE UNIQUE INDEX uq_offers_live_entry ON offers (waitlist_entry_id) WHERE status IN ('AWAITING_ACK', 'PENDING');

ALTER TABLE resource_allocations ADD COLUMN queue_operation_id bigint;

ALTER TABLE resource_allocations DROP CONSTRAINT ck_resource_allocations_one_owner;

ALTER TABLE resource_allocations ADD CONSTRAINT ck_resource_allocations_one_owner CHECK (num_nonnulls(reservation_id, offer_id, queue_operation_id) = 1);

ALTER TABLE resource_allocations ADD CONSTRAINT fk_resource_allocations_queue_operation FOREIGN KEY(queue_operation_id, resource_id, start_time, end_time) REFERENCES queue_processing_operations (id, resource_id, protected_start, protected_end) ON DELETE RESTRICT;

ALTER TABLE resource_allocations ADD CONSTRAINT fk_resource_allocations_offer FOREIGN KEY(offer_id, resource_id, start_time, end_time) REFERENCES offers (id, resource_id, start_time, end_time) ON DELETE RESTRICT;

CREATE UNIQUE INDEX uq_resource_allocations_live_operation ON resource_allocations (queue_operation_id) WHERE released_at IS NULL AND queue_operation_id IS NOT NULL;
    """)
    _add_lifecycle_checks()


def _add_lifecycle_checks() -> None:
    op.execute(r"""
CREATE FUNCTION check_protected_allocation_state() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    previous_row jsonb;
    current_row jsonb;
    offer_keys bigint[] := ARRAY[]::bigint[];
    operation_keys bigint[] := ARRAY[]::bigint[];
    item jsonb;
    key bigint;
    owner_status text;
    allocation_count bigint;
    offer_count bigint;
BEGIN
    IF TG_OP <> 'INSERT' THEN previous_row := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN current_row := to_jsonb(NEW); END IF;
    FOREACH item IN ARRAY ARRAY[previous_row, current_row] LOOP
        IF item IS NULL THEN CONTINUE; END IF;
        IF TG_TABLE_NAME = 'resource_allocations' THEN
            offer_keys := array_append(offer_keys, (item->>'offer_id')::bigint);
            operation_keys := array_append(operation_keys, (item->>'queue_operation_id')::bigint);
        ELSIF TG_TABLE_NAME = 'offers' THEN
            offer_keys := array_append(offer_keys, (item->>'id')::bigint);
            operation_keys := array_append(operation_keys, (
                SELECT queue_processing_id FROM queue_selection_attempts
                WHERE operation_id = (item->>'selection_operation_id')::uuid));
        ELSIF TG_TABLE_NAME = 'queue_processing_operations' THEN
            operation_keys := array_append(operation_keys, (item->>'id')::bigint);
        ELSE
            operation_keys := array_append(operation_keys, (item->>'queue_processing_id')::bigint);
        END IF;
    END LOOP;
    FOR key IN SELECT DISTINCT k FROM unnest(operation_keys) k WHERE k IS NOT NULL ORDER BY k LOOP
        SELECT status INTO owner_status FROM queue_processing_operations WHERE id = key FOR UPDATE;
        IF NOT FOUND THEN CONTINUE; END IF;
        SELECT count(*) INTO allocation_count FROM resource_allocations
            WHERE queue_operation_id = key AND released_at IS NULL;
        SELECT count(*) INTO offer_count FROM offers o JOIN queue_selection_attempts a
            ON a.operation_id = o.selection_operation_id
            WHERE a.queue_processing_id = key AND o.status IN ('AWAITING_ACK', 'PENDING');
        IF (owner_status = 'PROCESSING' AND (allocation_count <> 1 OR offer_count <> 0))
            OR (owner_status = 'AWAITING_ACK' AND (allocation_count <> 0 OR offer_count <> 1
                OR NOT EXISTS (SELECT 1 FROM offers o JOIN queue_selection_attempts a
                    ON a.operation_id = o.selection_operation_id
                    WHERE a.queue_processing_id = key AND o.status = 'AWAITING_ACK')))
            OR (owner_status = 'COMPLETED' AND allocation_count <> 0)
            OR (owner_status = 'CLOSED' AND (allocation_count <> 0 OR offer_count <> 0)) THEN
            RAISE EXCEPTION 'Invalid queue allocation state for %', key
                USING ERRCODE = '23514', CONSTRAINT = 'ck_queue_processing_allocation_state';
        END IF;
    END LOOP;
    FOR key IN SELECT DISTINCT k FROM unnest(offer_keys) k WHERE k IS NOT NULL ORDER BY k LOOP
        SELECT status INTO owner_status FROM offers WHERE id = key FOR UPDATE;
        IF NOT FOUND THEN CONTINUE; END IF;
        SELECT count(*) INTO allocation_count FROM resource_allocations
            WHERE offer_id = key AND released_at IS NULL;
        IF (owner_status IN ('AWAITING_ACK', 'PENDING') AND allocation_count <> 1)
            OR (owner_status NOT IN ('AWAITING_ACK', 'PENDING') AND allocation_count <> 0) THEN
            RAISE EXCEPTION 'Invalid offer allocation state for %', key
                USING ERRCODE = '23514', CONSTRAINT = 'ck_offers_allocation_state';
        END IF;
    END LOOP;
    RETURN NULL;
END $$;
    """)
    for table in ("queue_processing_operations", "queue_selection_attempts", "offers", "resource_allocations"):
        op.execute(f"""
CREATE CONSTRAINT TRIGGER trg_{table}_protected_state
AFTER INSERT OR UPDATE OR DELETE ON {table}
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_protected_allocation_state();
        """)


def downgrade() -> None:
    # Refuse to discard workflow history or leave a processing/offer hold unowned.
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM queue_processing_operations)
        OR EXISTS (SELECT 1 FROM queue_selection_attempts)
        OR EXISTS (SELECT 1 FROM offers)
        OR EXISTS (SELECT 1 FROM resource_allocations WHERE queue_operation_id IS NOT NULL OR offer_id IS NOT NULL)
    THEN RAISE EXCEPTION 'Protected queue history must be preserved; downgrade refused';
    END IF;
END $$;
    """)
    for table in ("resource_allocations", "offers", "queue_selection_attempts", "queue_processing_operations"):
        op.execute(f"DROP TRIGGER trg_{table}_protected_state ON {table}")
    op.execute("DROP FUNCTION check_protected_allocation_state()")
    op.execute("ALTER TABLE resource_allocations DROP CONSTRAINT fk_resource_allocations_offer")
    op.execute("ALTER TABLE resource_allocations DROP CONSTRAINT fk_resource_allocations_queue_operation")
    op.execute("DROP INDEX uq_resource_allocations_live_operation")
    op.execute("ALTER TABLE resource_allocations DROP CONSTRAINT ck_resource_allocations_one_owner")
    op.execute("ALTER TABLE resource_allocations DROP COLUMN queue_operation_id")
    op.execute("ALTER TABLE resource_allocations ADD CONSTRAINT ck_resource_allocations_one_owner CHECK (num_nonnulls(reservation_id, offer_id) = 1)")
    op.drop_table("offers")
    op.drop_table("queue_selection_attempts")
    op.drop_table("queue_processing_operations")
