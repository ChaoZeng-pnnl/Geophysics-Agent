"""A stalled search must be retried once, not lose the search after 60 s.

Found while recording the frontend demo (2026-11-09): one search_hybrid call hit
the 60 s read timeout and the agent answered without the sources it asked for.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AOSS_MODEL_ID", "test-model")

import utilities  # noqa: E402


class ClientTimeoutTests(unittest.TestCase):
    def setUp(self):
        utilities._client = None

    def tearDown(self):
        utilities._client = None

    def test_client_times_out_at_30_s_and_retries_once(self):
        creds = mock.MagicMock()
        with mock.patch.dict(os.environ, {"AOSS_ENDPOINT": "https://example.aoss.test"}), \
             mock.patch.object(utilities.boto3, "Session") as session:
            session.return_value.get_credentials.return_value = creds
            client = utilities.get_client()
        t = client.transport
        self.assertTrue(t.retry_on_timeout)
        self.assertEqual(t.max_retries, 1)
        self.assertEqual(t.kwargs.get("timeout"), 30)
        # worst case no longer than the old single 60 s attempt
        self.assertLessEqual(utilities.SEARCH_TIMEOUT_S * (1 + utilities.SEARCH_MAX_RETRIES), 60)


if __name__ == "__main__":
    unittest.main()
