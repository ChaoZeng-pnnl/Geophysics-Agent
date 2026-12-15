"""Plots drawn but never printed were lost while the call reported success.

Found 2026-11-09 asking for plots on the SMI column: the sandbox code drew the
figure and stopped (stdout "<Figure size 1000x550 with 1 Axes>"), the tool
returned visual_artifacts: [] with no error, and the answer arrived without the
plot it described. Open figures are now captured after the code runs, and a call
that produces no figure is reported as a failure.
"""
import base64
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import utilities.sandbox_tools as st  # noqa: E402
from utilities.tool_call_record import is_error_output  # noqa: E402

PNG_A = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"A" * 120).decode()
PNG_B = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"B" * 120).decode()


def _run(stdout: str):
    """Call the tool with a sandbox that prints `stdout` (as content and structuredContent)."""
    stream = [{"result": {"content": [{"type": "text", "text": stdout}],
                          "structuredContent": {"stdout": stdout}}}]
    with mock.patch.object(st, "_invoke_in_persistent_session",
                           return_value=({"stream": stream}, "sid")) as call:
        summary, art = st.visualization_engine.func(
            plotting_code="plt.plot([1, 2])", figure_title="m against day", thread_id="t")
    return summary, art["structured_content"]["result"], call


class CaptureTests(unittest.TestCase):
    def test_the_epilogue_is_appended_to_the_code(self):
        _, _, call = _run(st._AUTO_FIGURE_MARK + PNG_A)
        code = call.call_args.kwargs["arguments"]["code"]
        self.assertTrue(code.startswith("plt.plot([1, 2])"))
        self.assertIn("get_fignums", code)

    def test_an_open_figure_is_returned_and_its_line_removed(self):
        summary, res, _ = _run("<Figure size 1000x550 with 1 Axes>\n" + st._AUTO_FIGURE_MARK + PNG_A)
        self.assertEqual(len(res["visual_artifacts"]), 1)
        self.assertEqual(res["visual_artifacts"][0].title, "m against day")
        self.assertNotIn(st._AUTO_FIGURE_MARK, summary)
        self.assertNotIn(PNG_A, summary)
        self.assertEqual(res["errors"], [])

    def test_a_figure_printed_by_the_code_is_not_shown_twice(self):
        _, res, _ = _run(PNG_A + "\n" + st._AUTO_FIGURE_MARK + PNG_B)
        self.assertEqual([a.data_base64 for a in res["visual_artifacts"]], [PNG_A])

    def test_no_figure_is_an_error_the_agent_sees(self):
        summary, res, _ = _run("['series', 'stages']")
        self.assertEqual(res["visual_artifacts"], [])
        self.assertIn("no_figure_produced", res["errors"])
        self.assertTrue(is_error_output(summary))
        self.assertIn("['series', 'stages']", summary)    # its own output is kept


class EpilogueRunsTests(unittest.TestCase):
    """The epilogue itself, run against real matplotlib (Modeling-tool venv)."""

    PY = Path(__file__).resolve().parents[2] / "Modeling-tool" / ".venv" / "bin" / "python"

    @unittest.skipUnless(PY.exists(), "Modeling-tool venv with matplotlib not present")
    def test_open_figures_are_printed_as_png_and_closed(self):
        code = ("import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\n"
                "plt.plot([1, 2]); plt.figure(); plt.plot([3, 1])\nplt.show()"
                + st._AUTO_FIGURE_EPILOGUE + "\nprint('left', len(plt.get_fignums()))")
        env = dict(os.environ, LD_LIBRARY_PATH="/share/apps/python/3.11.13/lib")
        out = subprocess.run([str(self.PY), "-c", code], capture_output=True, text=True,
                             env=env, timeout=120).stdout
        _, figs = st._split_auto_figures(out)
        self.assertEqual(len(figs), 2)
        self.assertTrue(all(base64.b64decode(f).startswith(b"\x89PNG") for f in figs))
        self.assertIn("left 0", out)

    @unittest.skipUnless(PY.exists(), "Modeling-tool venv with matplotlib not present")
    def test_code_without_matplotlib_prints_nothing(self):
        out = subprocess.run([str(self.PY), "-c", "x = 1" + st._AUTO_FIGURE_EPILOGUE],
                             capture_output=True, text=True, timeout=60,
                             env=dict(os.environ, LD_LIBRARY_PATH="/share/apps/python/3.11.13/lib"))
        self.assertEqual(out.stdout, "")
        self.assertEqual(out.returncode, 0)


class HungSandboxTests(unittest.TestCase):
    """A hung sandbox session cost ~5 min per call (60 s x botocore retries)."""

    def setUp(self):
        # A rebuilt client must stay the one the test has patched, never a real one.
        same = st._client
        patcher = mock.patch.object(st, "_make_client", side_effect=lambda: same)
        self.make_client = patcher.start()
        self.addCleanup(patcher.stop)
        st._last_call_at = None

    def test_the_client_waits_once_with_a_bounded_timeout(self):
        cfg = st._client.meta.config
        self.assertEqual(cfg.read_timeout, st.SANDBOX_READ_TIMEOUT_S)
        self.assertLessEqual(st.SANDBOX_READ_TIMEOUT_S, 120)
        self.assertEqual(cfg.retries.get("total_max_attempts"), 1)

    def test_a_read_timeout_resets_the_session_and_says_so(self):
        from botocore.exceptions import ReadTimeoutError
        st._session_ids[("t-hung", "analysis")] = "old-session"
        st._answered_sessions.add("old-session")               # in use: it holds loaded files
        with mock.patch.object(st._client, "invoke_code_interpreter",
                               side_effect=ReadTimeoutError(endpoint_url="https://x")) as call:
            with self.assertRaises(RuntimeError) as ctx:
                st._invoke_in_persistent_session("t-hung", "analysis", "executeCode", {"code": "1"})
        self.assertEqual(call.call_count, 1)                   # no retry against the hung session
        self.assertNotIn(("t-hung", "analysis"), st._session_ids)
        self.assertIn("load_tool_result_into_sandbox", str(ctx.exception))

    def test_a_new_session_that_hangs_is_retried_once_in_another_new_session(self):
        """Demo test 2026-11-10: the first call of a new conversation hung 90 s."""
        from botocore.exceptions import ReadTimeoutError
        st._session_ids.pop(("t-new", "visualization"), None)
        starts = iter(["fresh-1", "fresh-2"])
        answers = [ReadTimeoutError(endpoint_url="https://x"), {"stream": []}]
        with mock.patch.object(st, "_start_session", side_effect=lambda *a: next(starts)), \
                mock.patch.object(st._client, "invoke_code_interpreter", side_effect=answers) as call:
            response, sid = st._invoke_in_persistent_session(
                "t-new", "visualization", "writeFiles", {"content": []})
        self.assertEqual(call.call_count, 2)
        self.assertEqual(sid, "fresh-2")
        self.assertEqual([c.kwargs["sessionId"] for c in call.call_args_list], ["fresh-1", "fresh-2"])
        self.assertEqual(st._session_ids[("t-new", "visualization")], "fresh-2")

    def test_a_new_session_retried_once_and_still_hung_fails_loudly(self):
        from botocore.exceptions import ReadTimeoutError
        st._session_ids.pop(("t-new2", "analysis"), None)
        starts = iter(["fresh-a", "fresh-b"])
        with mock.patch.object(st, "_start_session", side_effect=lambda *a: next(starts)), \
                mock.patch.object(st._client, "invoke_code_interpreter",
                                  side_effect=ReadTimeoutError(endpoint_url="https://x")) as call:
            with self.assertRaises(RuntimeError):
                st._invoke_in_persistent_session("t-new2", "analysis", "executeCode", {"code": "1"})
        self.assertEqual(call.call_count, 2)                   # one retry, never more
        self.assertNotIn(("t-new2", "analysis"), st._session_ids)

    def test_a_session_that_has_answered_is_not_retried(self):
        from botocore.exceptions import ReadTimeoutError
        st._session_ids[("t-used", "analysis")] = "used-1"
        st._answered_sessions.add("used-1")
        with mock.patch.object(st._client, "invoke_code_interpreter",
                               side_effect=ReadTimeoutError(endpoint_url="https://x")) as call:
            with self.assertRaises(RuntimeError):
                st._invoke_in_persistent_session("t-used", "analysis", "executeCode", {"code": "1"})
        self.assertEqual(call.call_count, 1)                   # its files are gone: tell the agent

    def test_parallel_first_calls_share_one_session_and_never_overlap(self):
        """Demo test 2026-11-10: four parallel loads into a new sandbox each started
        a session under the same name, and one hung for 90 s."""
        import threading
        import time
        st._session_ids.pop(("t-par", "analysis"), None)
        started, in_flight, peak = [], [0], [0]
        guard = threading.Lock()

        def start(*_a):
            time.sleep(0.05)                                   # wide enough for a race
            started.append(f"s{len(started) + 1}")
            return started[-1]

        def invoke(**kwargs):
            with guard:
                in_flight[0] += 1
                peak[0] = max(peak[0], in_flight[0])
            time.sleep(0.02)
            with guard:
                in_flight[0] -= 1
            return {"stream": iter([{"result": {}}])}

        with mock.patch.object(st, "_start_session", side_effect=start), \
                mock.patch.object(st._client, "invoke_code_interpreter", side_effect=invoke):
            threads = [threading.Thread(target=st._invoke_in_persistent_session,
                                        args=("t-par", "analysis", "writeFiles", {"content": []}))
                       for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
        self.assertEqual(started, ["s1"])                      # one session, not four
        self.assertEqual(peak[0], 1)                           # one call in flight at a time

    def test_the_stream_is_read_before_the_next_call_may_start(self):
        st._session_ids[("t-stream", "analysis")] = "sx"
        with mock.patch.object(st._client, "invoke_code_interpreter",
                               return_value={"stream": iter([{"result": {"a": 1}}])}):
            response, _ = st._invoke_in_persistent_session("t-stream", "analysis", "executeCode", {})
        self.assertEqual(response["stream"], [{"result": {"a": 1}}])

    def test_a_client_idle_for_minutes_is_replaced_before_the_call(self):
        """Demo tests 2026-11-10: every 90 s hang was the first sandbox call after
        the agent sat idle; pooled connections had been dropped silently."""
        import time
        st._session_ids[("t-idle", "analysis")] = "si"
        with mock.patch.object(st._client, "invoke_code_interpreter", return_value={"stream": []}):
            st._invoke_in_persistent_session("t-idle", "analysis", "executeCode", {})
            self.assertEqual(self.make_client.call_count, 0)           # first call: nothing idle
            st._invoke_in_persistent_session("t-idle", "analysis", "executeCode", {})
            self.assertEqual(self.make_client.call_count, 0)           # used a moment ago
            st._last_call_at = time.monotonic() - (st.CLIENT_IDLE_REFRESH_S + 5)
            st._invoke_in_persistent_session("t-idle", "analysis", "executeCode", {})
            self.assertEqual(self.make_client.call_count, 1)           # idle: fresh connections
        self.assertLessEqual(st.CLIENT_IDLE_REFRESH_S, 120)

    def test_a_timeout_replaces_the_client(self):
        from botocore.exceptions import ReadTimeoutError
        st._session_ids[("t-to", "analysis")] = "st"
        st._answered_sessions.add("st")
        with mock.patch.object(st._client, "invoke_code_interpreter",
                               side_effect=ReadTimeoutError(endpoint_url="https://x")):
            with self.assertRaises(RuntimeError):
                st._invoke_in_persistent_session("t-to", "analysis", "executeCode", {})
        self.assertEqual(self.make_client.call_count, 1)

    def test_the_no_figure_message_points_to_analysis_engine(self):
        self.assertIn("analysis_engine", st.NO_FIGURE_ERROR)
        self.assertIn("placeholder", st.NO_FIGURE_ERROR)


if __name__ == "__main__":
    unittest.main()
