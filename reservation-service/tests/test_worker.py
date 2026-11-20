import unittest
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock, patch

from app import worker


class StopLoop(Exception):
    """Stop the repeating loop after the expected waits."""


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.completions = self.enterContext(patch.object(worker, "run_completion_pass"))
        # main() wiring tests do not connect to a real database.
        patcher = patch.object(worker, "run_queue_cleanup_pass")
        self.queue_cleanup = patcher.start()
        self.addCleanup(patcher.stop)
        delivery_patcher = patch.object(worker, "run_terminal_delivery_pass")
        self.terminal_delivery = delivery_patcher.start()
        self.addCleanup(delivery_patcher.stop)

    def test_cleanup_failure_does_not_skip_remote_work(self):
        from sqlalchemy.exc import OperationalError

        def poll(factory, *, process_offers, process_notifications):
            process_offers()
        with patch.object(worker, "get_settings", return_value=Mock()), \
                patch.object(worker, "run_offer_cleanup_pass", side_effect=OperationalError("", {}, Exception())), \
                patch.object(worker, "run_claim_delivery_pass"), \
                patch.object(worker, "run_queue_pass") as queue, \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            with self.assertLogs("app.worker", level="ERROR"):
                worker.main()
        queue.assert_called_once()

    def test_terminal_scan_failure_does_not_skip_queue_work(self):
        from sqlalchemy.exc import OperationalError

        self.terminal_delivery.side_effect = OperationalError("", {}, Exception())
        def poll(factory, *, process_offers, process_notifications):
            process_offers()
        with patch.object(worker, "get_settings", return_value=Mock()), \
                patch.object(worker, "run_offer_cleanup_pass"), \
                patch.object(worker, "run_claim_delivery_pass"), \
                patch.object(worker, "run_queue_pass") as queue, \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            with self.assertLogs("app.worker", level="ERROR"):
                worker.main()
        queue.assert_called_once()

    def test_slow_terminal_delivery_does_not_block_local_cleanup(self):
        entered, release = Event(), Event()
        def slow_delivery(*args):
            entered.set()
            assert release.wait(timeout=5)
        self.terminal_delivery.side_effect = slow_delivery
        def poll(factory, *, process_offers, process_notifications):
            try:
                process_offers()
                self.assertTrue(entered.wait(timeout=3))
                process_offers()
                self.assertEqual(self.terminal_delivery.call_count, 1)
                self.assertEqual(self.queue_cleanup.call_count, 2)
                self.assertEqual(cleanup.call_count, 2)
            finally:
                release.set()
        with patch.object(worker, "get_settings", return_value=Mock()), \
                patch.object(worker, "run_offer_cleanup_pass") as cleanup, \
                patch.object(worker, "run_claim_delivery_pass"), \
                patch.object(worker, "run_queue_pass"), \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            worker.main()

    def test_failed_delivery_scan_does_not_skip_queue_selection(self):
        from sqlalchemy.exc import OperationalError

        settings = Mock()
        def poll(factory, *, process_offers, process_notifications):
            process_offers()
        with patch.object(worker, "get_settings", return_value=settings), \
                patch.object(worker, "run_offer_cleanup_pass"), \
                patch.object(worker, "run_claim_delivery_pass", side_effect=OperationalError("", {}, Exception())), \
                patch.object(worker, "run_queue_pass") as queue, \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            worker.main()
        queue.assert_called_once()

    def test_notification_pass_processes_offers_reminders_and_bookings(self):
        factory = Mock()
        with patch.object(worker, "run_offer_notification_pass", return_value=2) as offers, \
                patch.object(worker, "run_room_reminder_pass", return_value=1) as reminders, \
                patch.object(worker, "run_booking_notification_pass", return_value=3) as bookings:
            self.assertEqual(worker.run_notification_pass(factory), 6)
        offers.assert_called_once_with(factory)
        reminders.assert_called_once_with(factory)
        bookings.assert_called_once_with(factory)

    def test_one_failed_notification_type_does_not_prevent_the_other(self):
        for failed in ("offers", "reminders", "bookings"):
            with self.subTest(failed=failed):
                factory = Mock()
                with patch.object(worker, "run_offer_notification_pass", return_value=1) as offers, \
                        patch.object(worker, "run_room_reminder_pass", return_value=1) as reminders, \
                        patch.object(worker, "run_booking_notification_pass", return_value=1) as bookings:
                    {"offers": offers, "reminders": reminders, "bookings": bookings}[failed].side_effect = RuntimeError("offline")
                    with self.assertLogs("app.worker", level="ERROR"):
                        self.assertEqual(worker.run_notification_pass(factory), 2)
                offers.assert_called_once_with(factory)
                reminders.assert_called_once_with(factory)
                bookings.assert_called_once_with(factory)

    def test_slow_offer_pass_does_not_block_polling_or_start_another_pass(self):
        entered, release = Event(), Event()
        settings = Mock()

        def slow_offer(*args, **kwargs):
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("test did not release offer pass")

        def poll(factory, *, process_offers, process_notifications):
            try:
                process_offers()
                self.assertTrue(entered.wait(timeout=3))
                # This callback must return while the first remote pass is blocked.
                process_offers()
                self.assertEqual(offers.call_count, 1)
            finally:
                release.set()

        with patch.object(worker, "get_settings", return_value=settings), \
                patch.object(worker, "run_offer_cleanup_pass") as cleanup, \
                patch.object(worker, "run_queue_pass", side_effect=slow_offer) as offers, \
                patch.object(worker, "run_claim_delivery_pass"), \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            worker.main()
        self.assertEqual(cleanup.call_count, 2)
        self.assertEqual(self.queue_cleanup.call_count, 2)

    def test_slow_notification_pass_does_not_block_offer_scheduling_or_overlap(self):
        entered, release = Event(), Event()

        def slow_notification(*args, **kwargs):
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("test did not release notification pass")

        def poll(factory, *, process_offers, process_notifications):
            try:
                process_notifications()
                self.assertTrue(entered.wait(timeout=3))
                process_notifications()
                self.assertEqual(notifications.call_count, 1)
                process_offers()
                self.assertTrue(offer_started.wait(timeout=3))
            finally:
                release.set()

        offer_started = Event()
        with patch.object(worker, "get_settings", return_value=Mock()), \
                patch.object(worker, "run_notification_pass", side_effect=slow_notification) as notifications, \
                patch.object(worker, "run_queue_pass", side_effect=lambda *a, **k: offer_started.set()), \
                patch.object(worker, "run_no_show_loop", side_effect=poll):
            worker.main()

    def test_notification_failure_does_not_stop_no_show_or_offer_polling(self):
        offers = Mock()
        with patch.object(worker, "run_no_show_pass") as no_shows:
            with self.assertLogs("app.worker", level="ERROR"):
                with self.assertRaises(StopLoop):
                    worker.run_no_show_loop(
                        Mock(), process_offers=offers,
                        process_notifications=Mock(side_effect=RuntimeError("failed")),
                        wait=Mock(side_effect=[None, StopLoop]),
                    )
        self.assertEqual(no_shows.call_count, 2)
        self.assertEqual(offers.call_count, 2)

    def test_notifications_run_even_when_other_passes_fail(self):
        notifications = Mock()
        with patch.object(worker, "run_no_show_pass", side_effect=RuntimeError("failed")):
            with self.assertLogs("app.worker", level="ERROR"):
                with self.assertRaises(StopLoop):
                    worker.run_no_show_loop(
                        Mock(), process_offers=Mock(side_effect=RuntimeError("failed")),
                        process_notifications=notifications, wait=Mock(side_effect=StopLoop),
                    )
        notifications.assert_called_once_with()

    def test_offer_pass_runs_even_when_no_show_pass_fails(self):
        offers = Mock()
        with patch.object(worker, "run_no_show_pass", side_effect=RuntimeError("failed")):
            with self.assertLogs("app.worker", level="ERROR"):
                with self.assertRaises(StopLoop):
                    worker.run_no_show_loop(
                        Mock(), process_offers=offers, wait=Mock(side_effect=StopLoop),
                    )
        offers.assert_called_once_with()
        self.completions.assert_called_once()

    def test_completion_failure_does_not_skip_offers_or_next_poll(self):
        offers = Mock()
        self.completions.side_effect = RuntimeError("interrupted")
        with patch.object(worker, "run_no_show_pass") as no_shows, \
                self.assertLogs("app.worker", level="ERROR"), self.assertRaises(StopLoop):
            worker.run_no_show_loop(
                Mock(), process_offers=offers, wait=Mock(side_effect=[None, StopLoop]),
            )
        self.assertEqual(no_shows.call_count, 2)
        self.assertEqual(offers.call_count, 2)

    def test_offer_failure_does_not_stop_no_show_polling(self):
        with patch.object(worker, "run_no_show_pass") as no_shows:
            with self.assertLogs("app.worker", level="ERROR"):
                with self.assertRaises(StopLoop):
                    worker.run_no_show_loop(
                        Mock(), process_offers=Mock(side_effect=RuntimeError("failed")),
                        wait=Mock(side_effect=[None, StopLoop]),
                    )
        self.assertEqual(no_shows.call_count, 2)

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
