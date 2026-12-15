#!/usr/bin/env python3
"""Run a fixed set of questions against the deployed agent and save what comes back.

Each question runs on its own thread_id, so the runs are independent rather than
one conversation. For every question this writes:

    NN_<slug>.json          the raw ChatResponse
    NN_<slug>.md            query, answer, tool calls, citations, review items
    NN_<slug>_figN.png      any figure the agent rendered, decoded from base64

Usage:
    python3 run_queries.py [output_dir]

Requires network access to https://geophysics.pnnl.gov (PNNL network or VPN).
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

API = "https://geophysics.pnnl.gov/agent/query"
TIMEOUT_S = 900

QUERIES = [
    ("discovery",
     "List the SIP series that have been ingested, with the number of runs, the "
     "frequency range and the cell constant recorded for each."),
    ("kk_check",
     "Run a Kramers-Kronig consistency check on the most recent run of series "
     "col32_1mMNaCl. Report the valid frequency band, any outliers, and whether "
     "it passed."),
    ("pelton_fit",
     "Fit a Pelton Cole-Cole model to the most recent run of col32_1mMNaCl using "
     "a cell constant of 2.85 cm. Report chargeability, tau and c with their "
     "uncertainties, and say whether any parameter is resting on a bound."),
    ("series_trend",
     "For series col11_10mMNaCl, fit every run and plot chargeability and tau "
     "against measurement date. Say which runs failed and why."),
    ("literature",
     "What mechanisms explain an increase in SIP imaginary conductivity during "
     "mineral precipitation? Cite the sources you used."),
    ("geochemistry",
     "For a solution of 10 mM NaCl with 0.5 mmol/L Fe(2) and 0.2 mmol/L S(-2) at "
     "pH 7 and pe -3, run PHREEQC speciation and tell me which iron sulfide "
     "phases are supersaturated. Then say what that does, and does not, tell us "
     "about a measured rise in imaginary conductivity."),
]


def post(query: str, thread_id: str) -> dict:
    """POST one question. curl rather than requests: no third-party deps here."""
    payload = json.dumps(
        {"query": query, "thread_id": thread_id, "expertise_level": "Technical"}
    )
    proc = subprocess.run(
        ["curl", "-sS", "-X", "POST", API,
         "-H", "Content-Type: application/json",
         "--max-time", str(TIMEOUT_S), "-d", payload],
        capture_output=True, text=True, timeout=TIMEOUT_S + 30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"curl failed ({proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def write_markdown(path: Path, idx: int, slug: str, query: str, thread_id: str,
                   elapsed: float, body: dict, figures: list[Path]) -> None:
    reply = body.get("reply") or {}
    lines = [
        f"# Run {idx:02d} — {slug}",
        "",
        f"- **Asked:** {query}",
        f"- **thread_id:** `{thread_id}`",
        f"- **Elapsed:** {elapsed:.1f} s",
        f"- **Captured:** {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
    ]

    tools = reply.get("tool_results") or []
    if tools:
        lines += ["## Tools called", ""]
        for t in tools:
            title = t.get("tool_title") or ""
            lines.append(f"- `{t.get('tool_name')}`" + (f" — {title}" if title else ""))
        lines.append("")

    lines += ["## Answer", "", (reply.get("text") or "_(no text returned)_").strip(), ""]

    if figures:
        lines += ["## Figures", ""]
        for f in figures:
            lines.append(f"![{f.stem}]({f.name})")
        lines.append("")

    cites = reply.get("citations") or []
    if cites:
        lines += ["## Citations", ""]
        for c in cites:
            who = c.get("authors") or "unknown"
            lines.append(
                f"- {who} ({c.get('publish_year') or 'n.d.'}) — {c.get('title') or ''}"
                f"  \n  `{c.get('chunk_id')}`"
            )
        lines.append("")

    reviews = reply.get("review_items") or []
    if reviews:
        lines += ["## Review items raised", ""]
        for r in reviews:
            lines.append(f"- {json.dumps(r, ensure_ascii=False)}")
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    index = ["# Live query runs", "", f"Captured {stamp} against {API}", ""]

    for idx, (slug, query) in enumerate(QUERIES, start=1):
        thread_id = f"report-{stamp}-{idx:02d}"
        print(f"[{idx}/{len(QUERIES)}] {slug} …", flush=True)
        started = time.time()
        try:
            body = post(query, thread_id)
        except Exception as exc:                      # noqa: BLE001 - recorded, not swallowed
            elapsed = time.time() - started
            print(f"    FAILED after {elapsed:.0f}s: {exc}", flush=True)
            (out_dir / f"{idx:02d}_{slug}.error.txt").write_text(
                f"{query}\n\n{exc}\n", encoding="utf-8")
            index.append(f"- {idx:02d} {slug} — **failed**: {exc}")
            continue
        elapsed = time.time() - started

        (out_dir / f"{idx:02d}_{slug}.json").write_text(
            json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")

        figures: list[Path] = []
        for n, img in enumerate((body.get("reply") or {}).get("images") or [], start=1):
            raw = img.get("data_base64")
            if not raw:
                continue
            ext = "png" if "png" in (img.get("mime_type") or "png") else "jpg"
            fig = out_dir / f"{idx:02d}_{slug}_fig{n}.{ext}"
            fig.write_bytes(base64.b64decode(raw))
            figures.append(fig)

        write_markdown(out_dir / f"{idx:02d}_{slug}.md", idx, slug, query,
                       thread_id, elapsed, body, figures)

        text = ((body.get("reply") or {}).get("text") or "")
        n_tools = len((body.get("reply") or {}).get("tool_results") or [])
        print(f"    ok in {elapsed:.0f}s — {n_tools} tool calls, "
              f"{len(text)} chars, {len(figures)} figures", flush=True)
        index.append(
            f"- {idx:02d} [{slug}]({idx:02d}_{slug}.md) — {elapsed:.0f} s, "
            f"{n_tools} tool calls, {len(figures)} figures")

    (out_dir / "INDEX.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print("done", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
