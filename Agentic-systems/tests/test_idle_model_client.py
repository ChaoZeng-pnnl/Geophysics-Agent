"""The first model call after idle minutes waited out a dead connection.

Idle test 2026-11-10: Q1 asked after 10 idle minutes sat 63 s before the agent's
first step, twice out of twice; asked straight after another question it did not.
The model's pooled connections had been dropped while idle, and the call waited
its 60 s read timeout before the retry got through.
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("LLM_MODEL_NAME", "us.anthropic.claude-sonnet-5-5")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

import utilities.models as models  # noqa: E402


class IdleModelClientTests(unittest.TestCase):
    def setUp(self):
        models._last_used_at = None
        self.original = models.geophysics_model.client
        self.addCleanup(setattr, models.geophysics_model, "client", self.original)

    def test_first_request_and_back_to_back_requests_keep_the_client(self):
        with mock.patch.object(models, "_build_client") as build:
            self.assertFalse(models.refresh_model_client_if_idle())    # nothing has gone idle yet
            models.mark_model_used()
            self.assertFalse(models.refresh_model_client_if_idle())    # used a moment ago
        build.assert_not_called()
        self.assertIs(models.geophysics_model.client, self.original)

    def test_a_client_idle_for_minutes_is_replaced(self):
        fresh = mock.MagicMock(name="fresh-bedrock-client")
        models._last_used_at = time.monotonic() - (models.MODEL_CLIENT_IDLE_REFRESH_S + 5)
        with mock.patch.object(models, "_build_client", return_value=fresh):
            self.assertTrue(models.refresh_model_client_if_idle())
        self.assertIs(models.geophysics_model.client, fresh)           # the model the agent holds
        self.assertLessEqual(models.MODEL_CLIENT_IDLE_REFRESH_S, 120)

    def test_the_query_endpoint_refreshes_at_the_start_and_marks_use_at_the_end(self):
        src = (Path(__file__).resolve().parents[1] / "main.py").read_text()
        body = src.split("async def query_endpoint", 1)[1]
        self.assertLess(body.index("refresh_model_client_if_idle()"), body.index("ainvoke"))
        self.assertIn("mark_model_used()", body.split("finally:", 1)[1][:400])


if __name__ == "__main__":
    unittest.main()
