import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from app import worker


class StopLoop(Exception):
    """Stop the repeating loop after the expected waits."""


class WorkerTests(unittest.TestCase):
    def test_run_no_show_loop_schedules_from_pass_starts(self):
        simulated_utc = [datetime(2030, 1, 5, 15, tzinfo=UTC)]
        simulated_monotonic = [0.0]
        pass_durations = iter((5.0, 35.0))
        waits = []
        pass_times = []

        def fake_clock():
            return simulated_utc[0]

        def fake_monotonic_clock():
            return simulated_monotonic[0]

        def fake_pass(as_of, session_factory):
            if not pass_times:
                self.assertEqual(waits, [])
            pass_times.append(as_of)
            duration = next(pass_durations)
            simulated_utc[0] += timedelta(seconds=duration)
            simulated_monotonic[0] += duration

        def fake_wait(seconds):
            waits.append(seconds)
            simulated_utc[0] += timedelta(seconds=seconds)
            simulated_monotonic[0] += seconds
            if len(waits) == 2:
                raise StopLoop

        with patch.object(
            worker,
            "run_no_show_pass",
            Mock(side_effect=fake_pass),
        ) as pass_mock:
            with self.assertRaises(StopLoop):
                worker.run_no_show_loop(
                    Mock(),
                    clock=fake_clock,
                    monotonic_clock=fake_monotonic_clock,
                    wait=fake_wait,
                )

        self.assertEqual(pass_mock.call_count, 2)
        self.assertEqual(pass_times[0], datetime(2030, 1, 5, 15, tzinfo=UTC))
        self.assertEqual(
            pass_times[1] - pass_times[0],
            timedelta(seconds=30),
        )
        self.assertEqual(waits, [25.0, 0.0])

    def test_run_no_show_loop_retries_after_pass_failure(self):
        simulated_utc = [datetime(2030, 1, 5, 15, tzinfo=UTC)]
        simulated_monotonic = [0.0]
        waits = []
        pass_times = []

        def fake_clock():
            return simulated_utc[0]

        def fake_monotonic_clock():
            return simulated_monotonic[0]

        def fake_pass(as_of, session_factory):
            pass_times.append(as_of)
            if len(pass_times) == 1:
                raise RuntimeError("Simulated pass failure")

        def fake_wait(seconds):
            waits.append(seconds)
            simulated_utc[0] += timedelta(seconds=seconds)
            simulated_monotonic[0] += seconds
            if len(waits) == 2:
                raise StopLoop

        with patch.object(
            worker,
            "run_no_show_pass",
            Mock(side_effect=fake_pass),
        ) as pass_mock:
            with self.assertLogs("app.worker", level="ERROR") as logs:
                with self.assertRaises(StopLoop):
                    worker.run_no_show_loop(
                        Mock(),
                        clock=fake_clock,
                        monotonic_clock=fake_monotonic_clock,
                        wait=fake_wait,
                    )

        self.assertEqual(pass_mock.call_count, 2)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("No-show pass failed", logs.output[0])
        self.assertEqual(waits[0], 30.0)
        self.assertEqual(
            pass_times[1] - pass_times[0],
            timedelta(seconds=30),
        )
