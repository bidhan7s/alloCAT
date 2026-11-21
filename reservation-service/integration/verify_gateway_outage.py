"""Opt-in outage check for the disposable scrum97-booking Compose stack only.

Run from the repository root:
    python reservation-service/integration/verify_gateway_outage.py --run-isolated-outage

Uses only the standard library. Briefly stops test Backend, then restarts it in
finally. Never target the normal development stack with this check.
"""

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:5197"
COMPOSE = [
    "docker", "compose", "-p", "scrum97-booking",
    "-f", "reservation-service/compose.integration.yml",
    "-f", "reservation-service/compose.scrum97.yml",
]


def compose(*arguments):
    return subprocess.run(
        [*COMPOSE, *arguments], cwd=ROOT, check=True,
        capture_output=True, text=True, timeout=60,
    ).stdout


def gateway(path, *, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        ORIGIN + path, headers=headers,
        data=json.dumps(body).encode() if body is not None else None,
    )
    try:
        response = urlopen(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, json.load(response)


class GatewayOutageTests(unittest.TestCase):
    def test_valid_token_survives_outage_and_invalid_token_is_rejected(self):
        # Refuse to stop a service unless this specific disposable stack is up.
        running = compose("ps", "--status", "running", "--services").splitlines()
        self.assertTrue({"backend", "reservation", "frontend-proxy"}.issubset(running))
        email = f"scrum97-outage-{uuid4().hex}@example.com"
        credentials = {"email": email, "password": "Isolated outage test password!"}
        status, _, account = gateway("/api/v1/auth/register", body={
            **credentials, "name": "SCRUM-97 outage fixture",
        })
        self.assertEqual(status, 201)
        status, _, login = gateway("/api/v1/auth/login", body=credentials)
        self.assertEqual(status, 200)
        token = login["accessToken"]  # Kept only in memory; never printed.
        status, _, identity = gateway("/api/v1/users/me", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(identity["id"], account["id"])
        self.assertEqual(gateway("/api/v1/reservations", token=token)[0], 200)
        status, headers, rejected = gateway("/api/v1/reservations", token="invalid-token")
        self.assertEqual(status, 401)
        self.assertEqual(headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(rejected["detail"]["code"], "INVALID_OR_INACTIVE_ACCOUNT")

        try:
            compose("stop", "backend")
            status, headers, failure = gateway("/api/v1/reservations", token=token)
            self.assertEqual(status, 503)
            self.assertEqual(failure["detail"]["code"], "ACCOUNT_CHECK_UNAVAILABLE")
            self.assertTrue(failure["detail"]["retryable"])
            self.assertEqual(headers["Retry-After"], "5")
            self.assertEqual(headers["Cache-Control"], "no-store")
        finally:
            compose("start", "backend")
            # Container startup is asynchronous. Require usable gateway reads,
            # not just a running process, before returning control to the user.
            deadline = time.monotonic() + 45
            while True:
                try:
                    status, _, recovered = gateway("/api/v1/users/me", token=token)
                except (URLError, TimeoutError, json.JSONDecodeError):
                    status = 0
                if status == 200:
                    break
                if time.monotonic() >= deadline:
                    self.fail("Test Backend did not recover; inspect scrum97-booking logs")
                time.sleep(0.5)
        # No second login: the exact pre-outage token still identifies its owner.
        self.assertEqual(recovered["id"], account["id"])
        status, _, history = gateway("/api/v1/reservations", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(history["items"], [])


if __name__ == "__main__":
    if "--run-isolated-outage" not in sys.argv:
        raise SystemExit("Pass --run-isolated-outage to briefly stop test Backend")
    sys.argv.remove("--run-isolated-outage")
    unittest.main(verbosity=2)
