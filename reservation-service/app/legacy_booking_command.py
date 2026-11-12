"""Inspect or apply the legacy booking copy with explicit operator input."""

import argparse
import os
import sys

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from app.legacy_booking_copy import copy_missing_legacy_bookings
from app.legacy_booking_reader import (
    classify_legacy_booking,
    list_legacy_reservation_ids,
    verify_legacy_bookings,
)


def _database_location(url: URL) -> tuple[str, int, str | None]:
    host = url.query.get("host") or url.host or ""
    port = url.query.get("port") or url.port or 5432
    return str(host).lower(), int(port), url.database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect or copy legacy bookings")
    parser.add_argument("--apply", action="store_true", help="Copy missing bookings")
    args = parser.parse_args(argv)

    source_url = os.environ.get("LEGACY_DATABASE_URL")
    target_url = os.environ.get("RESERVATION_DATABASE_URL")
    if not source_url or not target_url:
        parser.error("LEGACY_DATABASE_URL and RESERVATION_DATABASE_URL are required")

    source_engine = None
    target_engine = None
    try:
        try:
            source_location = _database_location(make_url(source_url))
            target_location = _database_location(make_url(target_url))
            if source_location == target_location:
                print(
                    "Source and target must use different database locations",
                    file=sys.stderr,
                )
                return 1
            source_engine = create_engine(source_url)
            target_engine = create_engine(target_url)
        except Exception:
            print("Invalid database URL configuration", file=sys.stderr)
            return 1

        if args.apply:
            with source_engine.connect() as source:
                counts = copy_missing_legacy_bookings(source, target_engine)
                with target_engine.connect() as target:
                    verified = verify_legacy_bookings(source, target)
            print(
                f"Copied: {counts['copied']}; skipped: {counts['skipped']}; "
                f"verified: {verified}"
            )
            return 0

        counts = {"would_copy": 0, "identical": 0, "issues": 0}
        with source_engine.connect() as source, target_engine.connect() as target:
            for reservation_id in list_legacy_reservation_ids(source):
                result = classify_legacy_booking(source, target, reservation_id)
                status = result["status"]
                if status == "missing":
                    counts["would_copy"] += 1
                    print(f"Reservation {reservation_id}: would copy")
                elif status == "identical":
                    counts["identical"] += 1
                    print(f"Reservation {reservation_id}: identical")
                else:
                    counts["issues"] += 1
                    print(
                        f"Reservation {reservation_id}: {status}; "
                        f"missing rows {result['missing_rows']}; "
                        f"differing fields {result['differing_fields']}"
                    )
        print(
            f"Would copy: {counts['would_copy']}; identical: "
            f"{counts['identical']}; issues: {counts['issues']}"
        )
        return 1 if counts["issues"] else 0
    except (LookupError, ValueError) as exc:
        message = str(exc)
        if message.startswith(("Reservation ", "Legacy ", "Target allocation ")):
            print(f"Stopped: {message}", file=sys.stderr)
        else:
            print("Stopped: invalid booking data or configuration", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(f"Database operation failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    finally:
        if source_engine is not None:
            source_engine.dispose()
        if target_engine is not None:
            target_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
