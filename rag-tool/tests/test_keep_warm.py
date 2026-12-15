"""The first hybrid search after hours idle hung past both 30 s attempts.

Seen 2026-11-09 (after 3.5 h idle) and 2026-11-10 (overnight, in the demo
recording): keyword search answered at once, warm hybrid searches took 2-19 s.
The server now keeps the vector index warm with a small neural query.
"""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AOSS_MODEL_ID", "test-model")

import utilities  # noqa: E402


class KeepWarmTests(unittest.TestCase):
    def test_the_warm_query_is_neural_and_may_wait_past_a_user_search(self):
        client = mock.MagicMock()
        with mock.patch.object(utilities, "get_client", return_value=client):
            utilities.warm_index()
        kwargs = client.search.call_args.kwargs
        self.assertIn("neural", kwargs["body"]["query"])
        self.assertEqual(kwargs["body"]["size"], 1)
        self.assertGreater(kwargs["request_timeout"], utilities.SEARCH_TIMEOUT_S * 2)

    def test_the_loop_survives_a_failed_round_and_logs_it(self):
        calls = mock.MagicMock(side_effect=[TimeoutError("cold"), 1.5, 0.8])
        with mock.patch.object(utilities, "warm_index", calls), \
                self.assertLogs(utilities.logger, "WARNING") as logs:
            failures = utilities.keep_warm(interval_s=0, max_rounds=3)
        self.assertEqual(calls.call_count, 3)
        self.assertEqual(failures, 1)
        self.assertIn("TimeoutError", logs.output[0])

    def test_the_loop_stops_when_asked(self):
        stop = threading.Event()
        stop.set()
        with mock.patch.object(utilities, "warm_index") as warm:
            utilities.keep_warm(interval_s=0, stop=stop)
        warm.assert_not_called()

    def test_it_warms_often_and_the_server_starts_it(self):
        self.assertLessEqual(utilities.KEEP_WARM_INTERVAL_S, 900)
        src = (Path(__file__).resolve().parents[1] / "mcp_server.py").read_text()
        self.assertIn("threading.Thread(target=keep_warm", src)


if __name__ == "__main__":
    unittest.main()
