"""References were numbered per search, and searches were missing from Tool calls.

Found while recording the frontend demo (2026-11-09). One turn ran four
`search_hybrid` calls and one model tool:

- References listed [1]..[8] and then [2]..[6] again: each search numbers its
  hits from 1, and the turn merged them without renumbering;
- the panel said "Tool calls (1)": searches became citations only, so neither the
  four searches nor the one that timed out were shown.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import ToolMessage  # noqa: E402

from utilities.api_schema import Citation  # noqa: E402
from utilities.tool_call_record import is_error_output  # noqa: E402
from utilities.tools_result_parsing import (  # noqa: E402
    number_citations,
    parse_citations,
    rag_call_output,
)


def _search(*chunks):
    """A search_hybrid ToolMessage as the MCP adapter delivers it."""
    result = [{"chunk_id": cid, "content": f"text of {cid}", "score": 0.5,
               "metadata": {"title": f"Paper {cid}", "year": 2021, "doc_id": f"d{cid}",
                            "page_no": 3, "chunk_type": "text"}}
              for cid in chunks]
    return ToolMessage(content="ok", tool_call_id="t", name="search_hybrid",
                       artifact={"structured_content": {"result": result}})


class NumberCitationsTests(unittest.TestCase):
    def test_two_searches_are_numbered_once_across_the_turn(self):
        first = parse_citations(_search("a", "b", "c"))
        second = parse_citations(_search("b", "d", "e"))
        self.assertEqual([c.tag_number for c in second], [1, 2, 3])   # what each search does
        out = number_citations(first + second)
        self.assertEqual([c.chunk_id for c in out], ["a", "b", "c", "d", "e"])
        self.assertEqual([c.tag_number for c in out], [1, 2, 3, 4, 5])

    def test_chunks_without_an_id_are_dropped(self):
        out = number_citations([Citation(chunk_id=""), Citation(chunk_id="x")])
        self.assertEqual([(c.chunk_id, c.tag_number) for c in out], [("x", 1)])

    def test_inputs_are_not_mutated(self):
        cites = parse_citations(_search("p", "q"))
        number_citations([Citation(chunk_id="z")] + cites)
        self.assertEqual([c.tag_number for c in cites], [1, 2])


class RagCallOutputTests(unittest.TestCase):
    def test_a_search_reports_its_hits(self):
        msg = _search("a", "b")
        out = rag_call_output(msg, parse_citations(msg))
        self.assertEqual(out["hits"], 2)
        self.assertEqual(out["sources"][0], "Paper a · 2021 · p. 3 · text")
        self.assertFalse(is_error_output(out))

    def test_a_failed_search_is_reported_as_an_error(self):
        msg = ToolMessage(
            content="Error: ToolException(\"Error calling tool 'search_hybrid': ConnectionTimeout\")",
            tool_call_id="t", name="search_hybrid")
        out = rag_call_output(msg, parse_citations(msg))
        self.assertIn("ConnectionTimeout", out)
        self.assertTrue(is_error_output(out))


class ReplyAssemblyTests(unittest.TestCase):
    """main.py must route searches through both helpers."""

    def test_main_uses_the_helpers(self):
        src = (Path(__file__).resolve().parents[1] / "main.py").read_text()
        self.assertIn("filtered_citations = number_citations(reply_citations)", src)
        rag_branch = src.split("if is_rag_tool(tool_name):", 1)[1].split("elif is_viz_tool", 1)[0]
        self.assertIn("rag_call_output(msg, found)", rag_branch)
        self.assertIn("reply_tool_results.append(", rag_branch)


if __name__ == "__main__":
    unittest.main()
