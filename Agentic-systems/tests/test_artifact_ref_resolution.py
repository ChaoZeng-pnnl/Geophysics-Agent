"""Tests for finding the artifact a push actually meant.

The exact ref id is the contract, but in production the model hands over
whatever looked like a handle in the tool output it just read — a metadata_path
from the characterization service, its basename, a run id. Every one of those
names exactly one stored artifact, and bouncing them costs a turn and sends the
model back to plotting from memory. These tests pin down what is accepted and,
just as importantly, what stays refused.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utilities.artifact_manager import ArtifactManager  # noqa: E402

THREAD = "t-1"
SPECTRUM = {
    "series": "col11_10mMNaCl",
    "run_id": "20240104T174751_1988d5e7",
    "metadata_path": "/tmp/col11_10mMNaCl_20240104T174751_1988d5e7_spectrum_loop-1.json",
}


def _store():
    manager = ArtifactManager()
    spectrum = manager.store_tool_result(
        THREAD, "characterization__export_sip_spectrum", SPECTRUM, {"a": 1}
    )
    features = manager.store_tool_result(
        THREAD, "characterization__extract_sip_features",
        {"series": "col11_10mMNaCl", "metadata_path": "/tmp/col11_features_loop-1.json"},
        {"b": 2},
    )
    return manager, spectrum["artifact_ref_id"], features["artifact_ref_id"]


class ResolveRefTests(unittest.TestCase):
    def test_exact_id_resolves(self):
        manager, spectrum_id, _ = _store()
        self.assertEqual(manager.resolve_ref(THREAD, spectrum_id), spectrum_id)

    def test_metadata_path_resolves_to_the_artifact_that_reported_it(self):
        manager, spectrum_id, _ = _store()
        self.assertEqual(manager.resolve_ref(THREAD, SPECTRUM["metadata_path"]), spectrum_id)

    def test_basename_without_extension_resolves(self):
        """The exact form seen in production."""
        manager, spectrum_id, _ = _store()
        hint = "col11_10mMNaCl_20240104T174751_1988d5e7_spectrum_loop-1"
        self.assertEqual(manager.resolve_ref(THREAD, hint), spectrum_id)

    def test_tool_name_resolves_to_its_most_recent_result(self):
        manager, _, features_id = _store()
        self.assertEqual(manager.resolve_ref(THREAD, "extract_sip_features"), features_id)

    def test_a_hint_matching_two_different_tools_is_refused(self):
        """col11_10mMNaCl appears in both stored results: too ambiguous to guess."""
        manager, _, _ = _store()
        self.assertIsNone(manager.resolve_ref(THREAD, "col11_10mMNaCl"))

    def test_unknown_hint_resolves_to_nothing(self):
        manager, _, _ = _store()
        self.assertIsNone(manager.resolve_ref(THREAD, "no_such_thing"))
        self.assertIsNone(manager.resolve_ref(THREAD, ""))

    def test_an_unknown_hint_is_refused_even_with_the_cross_thread_fallback(self):
        """The fallback widens where we look, not what counts as a match."""
        manager, _, _ = _store()
        self.assertIsNone(manager.resolve_ref("other-thread", "no_such_tool"))

    def test_list_refs_reports_what_is_stored(self):
        manager, spectrum_id, features_id = _store()
        refs = {r["artifact_ref_id"] for r in manager.list_refs(THREAD)}
        self.assertEqual(refs, {spectrum_id, features_id})


if __name__ == "__main__":
    unittest.main()


class WrongThreadTests(unittest.TestCase):
    """The sandbox tools take thread_id from the model, and it defaults to a
    placeholder. Artifacts stored under the real thread must still be findable,
    or every push fails with artifact_not_found (as it did in production)."""

    def test_exact_id_resolves_from_the_placeholder_thread(self):
        manager, spectrum_id, _ = _store()
        self.assertEqual(manager.resolve_ref("shared-session-id", spectrum_id), spectrum_id)

    def test_tool_name_resolves_from_the_placeholder_thread(self):
        manager, spectrum_id, _ = _store()
        self.assertEqual(
            manager.resolve_ref("shared-session-id", "export_sip_spectrum"), spectrum_id
        )

    def test_truncated_id_resolves(self):
        manager, spectrum_id, _ = _store()
        self.assertEqual(manager.resolve_ref(THREAD, spectrum_id[:14]), spectrum_id)

    def test_list_refs_falls_back_to_every_thread(self):
        manager, spectrum_id, features_id = _store()
        refs = {r["artifact_ref_id"] for r in manager.list_refs("shared-session-id")}
        self.assertEqual(refs, {spectrum_id, features_id})


class LoadToolResultTests(unittest.TestCase):
    """The id-free path: name the tool, get its latest result in the sandbox.

    The model repeatedly invented artifact ids it had never seen (a real one is
    `artifact_` + 12 hex), so the id was taken out of the loop entirely.
    """

    def test_tool_name_finds_the_latest_result(self):
        manager, spectrum_id, _ = _store()
        second = manager.store_tool_result(
            THREAD, "characterization__export_sip_spectrum", {"run_id": "later"}, {}
        )["artifact_ref_id"]
        self.assertEqual(manager.resolve_ref(THREAD, "export_sip_spectrum"), second)
        self.assertNotEqual(second, spectrum_id)

    def test_unknown_tool_name_resolves_to_nothing(self):
        manager, _, _ = _store()
        self.assertIsNone(manager.resolve_ref(THREAD, "run_phreeqc_speciation"))

    def test_fabricated_id_is_not_matched_to_something_else(self):
        """The exact production failure: a plausible but invented id."""
        manager, _, _ = _store()
        self.assertIsNone(manager.resolve_ref(THREAD, "artifact_f8b8c8e4"))


class CaptureCallbackTests(unittest.TestCase):
    """Results have to be in the store while the turn is still running.

    The compression pass in _run_agent stores them only after the graph
    returns, so a mid-turn sandbox load found an empty store and the model
    fell back to synthesising curves.
    """

    def test_a_finished_tool_call_is_stored_immediately(self):
        from utilities.artifact_manager import artifact_manager, make_capture_callback

        callback = make_capture_callback("t-live")
        callback.on_tool_start({"name": "characterization__export_sip_spectrum"}, "{}", run_id="r1")
        callback.on_tool_end('{"freq_hz": [1, 2, 3]}', run_id="r1")

        ref = artifact_manager.resolve_ref("t-live", "export_sip_spectrum")
        self.assertIsNotNone(ref)
        self.assertEqual(artifact_manager.get_content("t-live", ref), '{"freq_hz": [1, 2, 3]}')

    def test_sandbox_tools_results_are_not_captured(self):
        """Loading a load's own output back into the sandbox is not useful."""
        from utilities.artifact_manager import artifact_manager, make_capture_callback

        callback = make_capture_callback("t-skip")
        callback.on_tool_start({"name": "visualization_engine"}, "{}", run_id="r2")
        callback.on_tool_end("plot done", run_id="r2")
        # list_refs falls back across threads by design, so ask the precise
        # question: nothing was stored under this tool's name.
        self.assertIsNone(artifact_manager.resolve_ref("t-skip", "visualization_engine"))
