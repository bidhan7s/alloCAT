"""Release protection boundaries and real PostgreSQL transaction checks."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers

from app.core.db import Base
from app.models import (
    Offer, QueueProcessingOperation, QueueSelectionAttempt, Reservation, ResourceAllocation,
)
from app.modules.reservations.queue_release import protect_released_capacity

START = datetime(2030, 1, 6, 14, tzinfo=UTC)
END = START + timedelta(hours=1)


def test_normal_import_registers_every_fk_target():
    configure_mappers()
    for table in Base.metadata.sorted_tables:
        for foreign_key in table.foreign_keys:
            assert foreign_key.column is not None
    assert {Offer.__table__, QueueProcessingOperation.__table__, QueueSelectionAttempt.__table__} <= set(Base.metadata.tables.values())


@pytest.mark.parametrize('remaining,reason', [
    (timedelta(minutes=15), None),
    (timedelta(minutes=15) - timedelta(microseconds=1), 'INSUFFICIENT_TIME'),
    (timedelta(0), 'INTERVAL_ENDED'),
    (-timedelta(seconds=1), 'INTERVAL_ENDED'),
])
def test_release_time_boundaries(remaining, reason):
    session = Mock(spec=Session)
    reservation = Reservation(id=1, user_id=7, resource_id=12, start_time=START, end_time=END)
    operation = protect_released_capacity(session, reservation, END - remaining, reason='NO_SHOW')
    assert operation.close_reason == reason
    assert operation.status == ('CLOSED' if reason else 'PROCESSING')
    added = [call.args[0] for call in session.add.call_args_list]
    assert len(added) == (1 if reason else 2)
    if reason:
        assert operation.protected_start is None
        assert operation.protected_end is None
    else:
        assert operation.protected_start == END - remaining
        assert isinstance(added[-1], ResourceAllocation)
    session.commit.assert_not_called()


@pytest.fixture
def engine():
    url = os.getenv('MIGRATION_TEST_DATABASE_URL')
    if not url:
        pytest.skip('Set MIGRATION_TEST_DATABASE_URL for real PostgreSQL checks')
    admin = create_engine(url)
    schema = f'test_release_{uuid4().hex}'
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = make_url(url).update_query_dict({'options': f'-csearch_path={schema},public -cstatement_timeout=10000'})
    db = create_engine(isolated)
    try:
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, '-m', 'alembic', '-c', str(root / 'alembic.ini'), 'upgrade', 'head'],
            cwd=root, env={**os.environ, 'DATABASE_URL': isolated.render_as_string(hide_password=False)},
            capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        yield db
    finally:
        db.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def booking(engine, *, end=END):
    with Session(engine) as db:
        row = Reservation(user_id=7, resource_id=12, start_time=START, end_time=end,
                          checkin_deadline=START + timedelta(minutes=15))
        row.allocation = ResourceAllocation(resource_id=12, start_time=START, end_time=end)
        db.add(row)
        db.commit()
        return row.id


def test_cancellation_protects_and_preserves_history(engine):
    from app.modules.reservations import service
    reservation_id = booking(engine)
    with Session(engine) as db, patch.object(service, 'datetime') as clock:
        clock.now.return_value = START - timedelta(hours=1)
        result = service.cancel_reservation(db, 7, reservation_id)
        assert result['status'] == 'CANCELLED'
    with Session(engine) as db:
        operation = db.scalar(select(QueueProcessingOperation))
        assert operation.status == 'PROCESSING'
        assert operation.queue_start == START
        assert db.get(Reservation, reservation_id).status == 'CANCELLED'
        allocations = db.scalars(select(ResourceAllocation).order_by(ResourceAllocation.id)).all()
        assert allocations[0].released_at is not None
        assert allocations[1].queue_operation_id == operation.id
        assert allocations[1].released_at is None
        other = Reservation(user_id=8, resource_id=12, start_time=START, end_time=END)
        other.allocation = ResourceAllocation(resource_id=12, start_time=START, end_time=END)
        db.add(other)
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize('remaining,reason', [(14, 'INSUFFICIENT_TIME'), (0, 'INTERVAL_ENDED'), (15, None)])
def test_no_show_boundary_commits_without_invalid_hold(engine, remaining, reason):
    from app.modules.reservations.no_show import mark_no_show
    reservation_id = booking(engine)
    at = END - timedelta(minutes=remaining)
    with Session(engine) as db:
        assert mark_no_show(db, reservation_id, at)
        assert not mark_no_show(db, reservation_id, at)
    with Session(engine) as db:
        operation = db.scalar(select(QueueProcessingOperation))
        assert operation.close_reason == reason
        assert operation.protected_start == (None if reason else at)
        assert len(db.scalars(select(QueueProcessingOperation)).all()) == 1
        holds = db.scalars(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None))).all()
        assert len(holds) == (0 if reason else 1)


def test_hold_insertion_failure_rolls_back_cancellation(engine):
    from app.modules.reservations import service
    reservation_id = booking(engine)
    with Session(engine) as db, patch.object(service, 'datetime') as clock:
        clock.now.return_value = START - timedelta(hours=1)
        original_add = db.add
        def reject_hold(row):
            if isinstance(row, ResourceAllocation):
                raise RuntimeError('injected hold failure')
            original_add(row)
        with patch.object(db, 'add', side_effect=reject_hold):
            with pytest.raises(RuntimeError, match='injected hold failure'):
                service.cancel_reservation(db, 7, reservation_id)
    with Session(engine) as db:
        assert db.get(Reservation, reservation_id).status == 'CONFIRMED'
        assert db.scalar(select(QueueProcessingOperation)) is None
        assert db.scalar(select(ResourceAllocation)).released_at is None


def test_concurrent_no_show_creates_one_operation(engine):
    from app.modules.reservations.no_show import mark_no_show
    reservation_id = booking(engine)
    barrier = Barrier(2)
    def release():
        with Session(engine) as db:
            barrier.wait(timeout=10)
            return mark_no_show(db, reservation_id, START + timedelta(minutes=15))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(release) for _ in range(2)]
        assert sorted(f.result(timeout=20) for f in futures) == [False, True]
    with Session(engine) as db:
        assert len(db.scalars(select(QueueProcessingOperation)).all()) == 1
        assert len(db.scalars(select(ResourceAllocation).where(ResourceAllocation.released_at.is_(None))).all()) == 1


def test_processing_without_protection_cannot_commit(engine):
    reservation_id = booking(engine)
    with Session(engine) as db:
        db.add(QueueProcessingOperation(
            source_reservation_id=reservation_id, release_reason='CANCELLATION',
            resource_id=12, queue_start=START, queue_end=END,
            protected_start=START, protected_end=END,
        ))
        with pytest.raises(IntegrityError):
            db.commit()
