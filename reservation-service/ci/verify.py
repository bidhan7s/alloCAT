"""Run Reservation tests and an authenticated smoke check on disposable CI PostgreSQL."""

import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "reservation-service"


def run(args, cwd, env, *, timeout=180):
    subprocess.run([sys.executable, *args], cwd=cwd, env=env, check=True, timeout=timeout)


def wait_for_database(url):
    engine = create_engine(url, connect_args={"connect_timeout": 2})
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                return
            except OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("CI PostgreSQL did not become ready") from None
                time.sleep(0.5)
    finally:
        engine.dispose()


def wait_for_api(process, url):
    deadline = time.monotonic() + 30
    with httpx.Client(timeout=2, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("CI API exited before becoming ready")
            try:
                if client.get(url).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
    raise RuntimeError("CI API did not become ready")


def main():
    # Use a dedicated throwaway server. Refuse reuse rather than erase databases.
    url = make_url(os.environ["CI_POSTGRES_URL"])
    if url.drivername != "postgresql+psycopg" or url.database != "reservation_ci":
        raise ValueError("CI_POSTGRES_URL must select a disposable reservation_ci database")
    wait_for_database(url)
    base_env = {
        **os.environ, "PYTHONPATH": "", "APP_ENV": "test",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    backend_token, waitlist_token = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
    # Both apps have an 'app' package: run them in separate processes/directories.
    unit_env = {**base_env, "DATABASE_URL": str_url(url),
                "BACKEND_INTERNAL_TOKEN": backend_token, "WAITLIST_INTERNAL_TOKEN": waitlist_token,
                "MIGRATION_TEST_DATABASE_URL": str_url(url)}
    # The suite also starts real peers/replicas and checks restart recovery.
    run(["-m", "pytest", "tests", "-q"], SERVICE, unit_env, timeout=1200)

    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            for name in ("backend_integration", "reservations_integration"):
                if connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"),
                                     {"name": name}):
                    raise RuntimeError(f"CI database {name} already exists; use a fresh server")
            for name in ("backend_integration", "reservations_integration"):
                connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        engine.dispose()

    backend_url = str_url(url.set(database="backend_integration"))
    reservation_url = str_url(url.set(database="reservations_integration"))
    backend_env = {
        **base_env, "DATABASE_URL": backend_url, "JWT_SECRET": secrets.token_urlsafe(48),
        "BACKEND_INTERNAL_TOKEN": backend_token,
        "CATALOG_AVAILABILITY_SOURCE": "reservation_service",
        "RESERVATION_API_URL": "http://127.0.0.1:8002",
    }
    reservation_env = {
        **base_env, "DATABASE_URL": reservation_url, "BACKEND_API_URL": "http://127.0.0.1:8000",
        "BACKEND_INTERNAL_TOKEN": backend_token, "WAITLIST_INTERNAL_TOKEN": waitlist_token,
        "WAITLIST_API_URL": "http://127.0.0.1:8001",
    }
    waitlist_env = {
        **base_env, "WAITLIST_APP_ENV": "test", "WAITLIST_DATABASE_URL": backend_url,
        "WAITLIST_BACKEND_API_URL": "http://127.0.0.1:8000",
        "WAITLIST_RESERVATION_API_URL": "http://127.0.0.1:8002",
        "WAITLIST_INTERNAL_TOKEN": waitlist_token,
    }
    reservation_env.pop("JWT_SECRET", None)
    run(["-m", "alembic", "upgrade", "head"], ROOT, backend_env)
    run(["-m", "app.seed"], ROOT / "backend", backend_env)
    run(["-m", "alembic", "upgrade", "head"], ROOT / "waitlist", waitlist_env)
    run(["-m", "alembic", "upgrade", "head"], SERVICE, reservation_env)

    processes = []
    with tempfile.TemporaryDirectory(prefix="reservation-ci-") as directory:
        logs = []
        try:
            for name, cwd, env, port in (
                ("backend", ROOT / "backend", backend_env, 8000),
                ("reservation", SERVICE, reservation_env, 8002),
                ("reservation-replica", SERVICE, reservation_env, 8003),
                ("waitlist", ROOT / "waitlist", waitlist_env, 8001),
                ("worker", SERVICE, reservation_env, None),
            ):
                # Refuse occupied ports rather than accidentally test a user's
                # existing service while the child fails to bind its address.
                if port is not None:
                    with socket.socket() as probe:
                        probe.bind(("127.0.0.1", port))
                log = open(Path(directory) / f"{name}.log", "w+")
                logs.append(log)
                command = ([sys.executable, "-m", "app.worker"] if port is None else
                           [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                            "--port", str(port)])
                process = subprocess.Popen(
                    command, cwd=cwd, env=env, stdout=log, stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                processes.append(process)
                if port is not None:
                    wait_for_api(process, f"http://127.0.0.1:{port}/health/ready")
            smoke_env = {
                **base_env, "LIVE_BACKEND_API_URL": "http://127.0.0.1:8000",
                "LIVE_RESERVATION_API_URL": "http://127.0.0.1:8002",
                "LIVE_RESERVATION_REPLICA_API_URL": "http://127.0.0.1:8003",
                # Required by the shared fixture, unused by this selected smoke test.
                "LIVE_UNAVAILABLE_API_URL": "http://127.0.0.1:9",
                "LIVE_BACKEND_DATABASE_URL": backend_url,
                "LIVE_RESERVATION_DATABASE_URL": reservation_url,
            }
            run(["-m", "unittest", "-v", "test_backend_integration.LiveBackendIntegrationTests."
                 "test_real_login_booking_history_and_storage_boundaries",
                 "test_account_limit_integration.LiveAccountLimitIntegrationTests",
                 "test_backend_integration.LiveBackendIntegrationTests."
                 "test_current_status_and_role_override_an_existing_valid_token",
                 "test_backend_integration.LiveBackendIntegrationTests."
                 "test_missing_and_invalid_tokens_and_history_permissions",
                 "test_personal_reservations_integration"],
                SERVICE / "integration", smoke_env, timeout=240)
            print("PASS: Reservation suite, authenticated smoke, and account-limit HTTP checks",
                  flush=True)
        except Exception:
            for log in logs:
                log.flush()
                log.seek(0)
                print(log.read()[-12000:], file=sys.stderr)
            raise
        finally:
            for process in processes:
                if process.poll() is None:
                    if os.name == "nt":
                        # A Windows venv launcher may own a child interpreter.
                        # Stop only this launched tree, including its log handles.
                        stopped = subprocess.run(
                            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=10, creationflags=subprocess.CREATE_NO_WINDOW,
                        )
                        if stopped.returncode and process.poll() is None:
                            process.kill()
                    else:
                        process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
            for log in logs:
                log.close()


def str_url(url):
    return url.render_as_string(hide_password=False)


if __name__ == "__main__":
    main()
