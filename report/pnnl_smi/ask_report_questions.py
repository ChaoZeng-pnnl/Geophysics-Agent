#!/usr/bin/env python3
"""Ask the deployed agent the report's example questions and save the answers verbatim.

SMI: the four demo questions (paper/video/make_video.py), one conversation, Technical depth.
Literature: the deck's slide-8 question, its own conversation.
Writes pnnl_smi/answers/<stamp>/{smi_q1..q4,literature}.md and *_tools.json.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ENDPOINT = "https://geophysics.pnnl.gov/agent/query"
TIMEOUT_S = 1500
OUT = Path(__file__).resolve().parent / "answers" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

SMI = [
    ("smi_q1", "I uploaded smi_layered_column (SIP spectra of the sediment layer after the 100% SMI "
               "layer, PNNL-30440 Fig. 3.48) and smi_layered_effluent (effluent conductivity against "
               "days, Fig. 3.52). What did I upload, and which stages give a usable τ and chargeability?"),
    ("smi_q2", "Which pore water did each stage see? Where do effluent and bulk σ′ disagree?"),
    ("smi_q3", "Did the solid surface change between day 15 and day 55, or only the pore fluid?"),
    ("smi_q4", "What could cause this according to the literature, and what single measurement would make it firm?"),
]
LIT = ("literature", "What does the literature say about how iron-mineral precipitation changes SIP "
                     "chargeability and relaxation time? Cite the sources.")


def ask(query: str, thread: str) -> dict:
    body = json.dumps({"query": query, "thread_id": thread, "expertise_level": "Technical"}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json"})
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        raw = json.loads(resp.read())
    if "reply" not in raw:
        raise RuntimeError(f"agent returned an error, not a reply: {json.dumps(raw)[:500]}")
    raw["_seconds"] = round(time.monotonic() - start, 1)
    return raw


def save(name: str, query: str, raw: dict) -> None:
    reply = raw["reply"]
    (OUT / f"{name}.md").write_text(f"*{query}*\n\n{reply.get('text', '')}\n")
    calls = [{"name": t.get("tool_name"), "input": t.get("tool_input")} for t in reply.get("tool_results") or []]
    (OUT / f"{name}_tools.json").write_text(json.dumps(calls, indent=1, default=str))
    (OUT / f"{name}_citations.json").write_text(json.dumps(reply.get("citations"), indent=1, default=str))
    names = [c["name"] for c in calls]
    print(f"{name}: {raw['_seconds']} s, {len(names)} tool calls: {names}", flush=True)


def main() -> int:
    OUT.mkdir(parents=True)
    stamp = int(time.time())
    thread = f"report-smi-{stamp}"
    for name, q in SMI:
        save(name, q, ask(q, thread))
    save(LIT[0], LIT[1], ask(LIT[1], f"report-lit-{stamp}"))
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
