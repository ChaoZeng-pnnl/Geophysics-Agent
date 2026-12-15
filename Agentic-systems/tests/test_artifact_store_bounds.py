"""Bounds and isolation for the artifact store.

Three P1 findings about the same object:

  - Nothing was ever evicted. This runs in a long-lived ECS task, so the
    process grew with traffic until something restarted it.
  - Every tool result was stored twice, and deep-copied both times: once by the
    capture callback as the call finished, once by the compression pass when the
    graph returned.
  - A lookup for a thread with no artifacts of its own fell back to *every*
    thread. The placeholder thread the sandbox tools default to needs that;
    a real conversation does not, and in a multi-user service it meant one
    user's tool output could be read, and listed, by another.

The placeholder fallback is load-bearing and stays — see WrongThreadTests in
test_artifact_ref_resolution.py, which this must not break.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utilities.artifact_manager import ArtifactManager  # noqa: E402

THREAD = "thread-a"
OTHER = "thread-b"
PLACEHOLDER = "shared-session-id"


def _store(manager, thread_id, tool_name, payload):
    return manager.store_tool_result(
        thread_id=thread_id,
        tool_name=tool_name,
        content=f"{tool_name}: {payload}",
        artifact={"structured_content": {"result": {"value": payload}}},
    )


class EvictionTests(unittest.TestCase):
    def test_per_thread_cap_is_enforced(self):
        manager = ArtifactManager(max_artifacts_per_thread=5)
        for i in range(20):
            _store(manager, THREAD, "export_sip_spectrum", i)

        refs = manager.list_refs(THREAD)
        self.assertEqual(len(refs), 5, "the store must not grow without bound")

    def test_eviction_drops_the_oldest_first(self):
        manager = ArtifactManager(max_artifacts_per_thread=3)
        ids = [_store(manager, THREAD, f"tool_{i}", i)["artifact_ref_id"] for i in range(5)]

        kept = {r["artifact_ref_id"] for r in manager.list_refs(THREAD)}
        self.assertEqual(kept, set(ids[2:]), "the three newest survive")
        # The evicted ones are genuinely gone, not merely unlisted.
        self.assertIsNone(manager.get_artifact(THREAD, ids[0]))
        self.assertIsNotNone(manager.get_artifact(THREAD, ids[-1]))

    def test_a_turns_working_set_is_not_evicted_at_the_default_cap(self):
        """The cap must be well clear of what one real analysis stores."""
        manager = ArtifactManager()
        ids = [
            _store(manager, THREAD, f"tool_{i}", i)["artifact_ref_id"]
            for i in range(15)
        ]
        self.assertEqual(len(manager.list_refs(THREAD)), 15)
        for ref in ids:
            self.assertIsNotNone(manager.get_artifact(THREAD, ref))

    def test_thread_cap_is_enforced(self):
        manager = ArtifactManager(max_threads=4)
        for i in range(12):
            _store(manager, f"thread-{i}", "export_sip_spectrum", i)

        live = sum(1 for i in range(12) if manager.list_refs(f"thread-{i}"))
        self.assertLessEqual(live, 4, "thread buckets must be bounded too")

    def test_the_writing_thread_survives_thread_eviction(self):
        """Evicting the bucket we are writing to would be absurd."""
        manager = ArtifactManager(max_threads=2)
        for i in range(8):
            ref = _store(manager, f"thread-{i}", "export_sip_spectrum", i)["artifact_ref_id"]
            self.assertIsNotNone(
                manager.get_artifact(f"thread-{i}", ref),
                "the artifact just stored must still be there",
            )


class DoubleStoreTests(unittest.TestCase):
    def test_storing_the_same_result_twice_reuses_the_first(self):
        manager = ArtifactManager()
        first = _store(manager, THREAD, "export_sip_spectrum", "payload")
        second = _store(manager, THREAD, "export_sip_spectrum", "payload")

        self.assertEqual(first["artifact_ref_id"], second["artifact_ref_id"])
        self.assertEqual(len(manager.list_refs(THREAD)), 1)

    def test_the_reused_summary_is_still_complete(self):
        """The second caller gets a usable summary, not a stub."""
        manager = ArtifactManager()
        _store(manager, THREAD, "export_sip_spectrum", "payload")
        second = _store(manager, THREAD, "export_sip_spectrum", "payload")

        self.assertEqual(second["tool_name"], "export_sip_spectrum")
        self.assertIn("payload", second["content_preview"])
        self.assertIn("artifact_summary", second)

    def test_a_different_result_from_the_same_tool_is_stored(self):
        manager = ArtifactManager()
        first = _store(manager, THREAD, "export_sip_spectrum", "run-1")
        second = _store(manager, THREAD, "export_sip_spectrum", "run-2")

        self.assertNotEqual(first["artifact_ref_id"], second["artifact_ref_id"])
        self.assertEqual(len(manager.list_refs(THREAD)), 2)

    def test_an_identical_result_from_another_tool_is_stored(self):
        manager = ArtifactManager()
        first = manager.store_tool_result(THREAD, "tool_a", "same", None)
        second = manager.store_tool_result(THREAD, "tool_b", "same", None)
        self.assertNotEqual(first["artifact_ref_id"], second["artifact_ref_id"])

    def test_the_real_double_store_pattern_collapses(self):
        """The shape the bug actually takes, which is interleaved.

        The capture callback stores each result as its call finishes, so a turn
        calling three tools stores A, B, C. The compression pass then runs when
        the graph returns and stores A, B, C again. The second A therefore
        arrives two entries after the first, which is why deduping only against
        the immediately preceding entry would fix nothing.
        """
        manager = ArtifactManager()
        calls = [("export_sip_spectrum", "arrays"),
                 ("run_kk_check", "qc"),
                 ("fit_cole_cole_model", "fit")]

        from_callback = [_store(manager, THREAD, t, p)["artifact_ref_id"] for t, p in calls]
        from_compression = [_store(manager, THREAD, t, p)["artifact_ref_id"] for t, p in calls]

        self.assertEqual(from_callback, from_compression)
        self.assertEqual(
            len(manager.list_refs(THREAD)), 3,
            "three tool calls must leave three artifacts, not six",
        )


class ThreadIsolationTests(unittest.TestCase):
    def test_a_real_thread_does_not_see_another_threads_artifacts(self):
        manager = ArtifactManager()
        ref = _store(manager, OTHER, "export_sip_spectrum", "secret")["artifact_ref_id"]

        self.assertIsNone(manager.get_artifact(THREAD, ref))
        self.assertIsNone(manager.resolve_ref(THREAD, ref))
        self.assertIsNone(manager.resolve_ref(THREAD, "export_sip_spectrum"))

    def test_a_real_thread_does_not_list_another_threads_artifacts(self):
        manager = ArtifactManager()
        _store(manager, OTHER, "export_sip_spectrum", "secret")

        self.assertEqual(
            manager.list_refs(THREAD), [],
            "an empty bucket must list nothing, not an inventory of other "
            "conversations' tool calls",
        )

    def test_the_sandbox_placeholder_still_finds_artifacts(self):
        """The documented reason the fallback exists. Must keep working."""
        manager = ArtifactManager()
        ref = _store(manager, THREAD, "export_sip_spectrum", "arrays")["artifact_ref_id"]

        self.assertEqual(manager.resolve_ref(PLACEHOLDER, ref), ref)
        self.assertEqual(manager.resolve_ref(PLACEHOLDER, "export_sip_spectrum"), ref)
        self.assertIsNotNone(manager.get_artifact(PLACEHOLDER, ref))
        self.assertTrue(manager.list_refs(PLACEHOLDER))

    def test_a_thread_with_its_own_artifacts_is_answered_from_them(self):
        manager = ArtifactManager()
        mine = _store(manager, THREAD, "export_sip_spectrum", "mine")["artifact_ref_id"]
        _store(manager, OTHER, "export_sip_spectrum", "theirs")

        self.assertEqual(manager.resolve_ref(THREAD, "export_sip_spectrum"), mine)
        self.assertEqual(
            {r["artifact_ref_id"] for r in manager.list_refs(THREAD)}, {mine}
        )


if __name__ == "__main__":
    unittest.main()
