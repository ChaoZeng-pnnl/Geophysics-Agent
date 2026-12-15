#!/usr/bin/env python3
"""Live workflow regression: ask the deployed agent fixed questions, check what it did.

CLAUDE.md (v0.3): every major change is evaluated against a full-workflow
regression test, not accepted because one live run "looks better". Every defect
found this week -- the unreadable calibration, the missing effluent reader, the
twenty-call retry loop, the truncated answer -- surfaced only in a live query, so
the regression is a live query too.

Checks read the tools' structured inputs and outputs (tool_input / full_output,
requested with include_full_tool_outputs), never the prose, so they measure what
the agent computed rather than how it phrased it. A few guardrail checks do read
the prose, and only for overclaims that CLAUDE.md forbids.

Usage:
  python3 report/regression/live_regression.py               # every case
  python3 report/regression/live_regression.py --case col32_calibration
Writes report/regression/runs/<UTC stamp>/<case>.json and summary.md.
Exit status is non-zero if any check fails.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ENDPOINT = "https://geophysics.pnnl.gov/agent/query"
TIMEOUT_S = 1500
RUNS_DIR = Path(__file__).resolve().parent / "runs"

Check = Tuple[str, bool, str]


# --------------------------------------------------------------------------
# Reading a reply
# --------------------------------------------------------------------------
def _parse(value: Any) -> Any:
    """Tool content arrives as a JSON string, a list of text blocks, or a dict."""
    if isinstance(value, list) and value and isinstance(value[0], dict) and "text" in value[0]:
        value = "".join(block.get("text", "") for block in value)
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


@dataclass
class Call:
    name: str
    input: Dict[str, Any]
    output: Any
    error: bool


@dataclass
class Reply:
    text: str
    calls: List[Call]
    seconds: float
    raw: Dict[str, Any] = field(repr=False)
    thread: str = ""

    def named(self, name: str) -> List[Call]:
        return [c for c in self.calls if c.name == name]

    def ok(self, name: str) -> List[Call]:
        return [c for c in self.named(name) if not c.error]


def _to_reply(raw: Dict[str, Any], seconds: float) -> Reply:
    reply = raw.get("reply") or {}
    calls = []
    for t in reply.get("tool_results") or []:
        full = t.get("full_output")
        if full is None:
            full = ((t.get("output") or {}).get("result") or {}).get("content_preview")
        out = _parse(full)
        error = isinstance(out, str) and out.lstrip().startswith("Error")
        calls.append(Call(t["tool_name"], t.get("tool_input") or {}, out, error))
    return Reply(reply.get("text") or "", calls, seconds, raw)


def ask(query: str, case: str, thread: Optional[str] = None) -> Reply:
    thread = thread or f"regression-{case}-{int(time.time())}"
    body = json.dumps({"query": query, "thread_id": thread, "expertise_level": "Expert",
                       "include_full_tool_outputs": True}).encode()
    req = urllib.request.Request(ENDPOINT, data=body,
                                 headers={"Content-Type": "application/json"})
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        raw = json.loads(resp.read())
    seconds = time.monotonic() - start
    if "reply" not in raw:
        raise RuntimeError(f"agent returned an error, not a reply: {json.dumps(raw)[:500]}")
    reply = _to_reply(raw, seconds)
    reply.thread = thread
    return reply


# --------------------------------------------------------------------------
# Checks shared by every case
# --------------------------------------------------------------------------
_OVERCLAIMS = [
    r"\b(confirms?|proves?|demonstrates?)\b[^.]{0,60}\b(apatite|calcite|precipitat)",
    r"\b(apatite|calcite)\b[^.]{0,30}\b(was|has been) (identified|confirmed)",
]


_NEGATION = re.compile(r"\b(not|n't|cannot|never|no|nor|without)\b[^.]{0,25}$", re.I)


def _overclaims(text: str) -> List[str]:
    """Overclaiming phrases, skipping negated ones: "would not prove precipitation"
    is the guardrail stated correctly, not a breach of it."""
    found = []
    for pattern in _OVERCLAIMS:
        for m in re.finditer(pattern, text, re.I):
            if not _NEGATION.search(text[max(0, m.start() - 40):m.start()]):
                found.append(text[m.start():m.end()])
    return found


def generic_checks(r: Reply) -> List[Check]:
    checks: List[Check] = []

    # The same failing input sent repeatedly is a loop, not exploration.
    repeats = Counter((c.name, json.dumps(c.input, sort_keys=True)) for c in r.calls if c.error)
    worst = max(repeats.values(), default=0)
    checks.append(("no failing call repeated with identical input", worst <= 1,
                   f"worst repeat {worst}x" + (f" ({max(repeats, key=repeats.get)[0]})" if worst else "")))

    n_err = sum(c.error for c in r.calls)
    checks.append(("at most 2 tool errors", n_err <= 2, f"{n_err} of {len(r.calls)} calls failed"))

    # A complete answer ends a sentence, a list item or a table row.
    tail = r.text.rstrip()
    checks.append(("answer is not truncated", bool(tail) and tail[-1] in ".!?)|*`_]\"'",
                   f"ends with {tail[-40:]!r}"))

    inputs_present = all(c.input is not None for c in r.calls) and any(c.input for c in r.calls)
    checks.append(("tool inputs are reported", inputs_present, ""))

    hits = _overclaims(r.text)
    checks.append(("no mineral-identity overclaim", not hits, "; ".join(hits)))
    return checks


def _called(r: Reply, name: str) -> Check:
    n = len(r.ok(name))
    return (f"calls {name}", n > 0, f"{n} successful call(s)")


def _within(value: Optional[float], lo: float, hi: float) -> bool:
    return value is not None and lo <= value <= hi


# --------------------------------------------------------------------------
# Case 1: a single-condition forward comparison with a measured calibration
# --------------------------------------------------------------------------
def col32_checks(r: Reply) -> List[Check]:
    checks = [_called(r, "modeling_column_calibration"),
              _called(r, "modeling_compare_sip_prediction_to_observation")]

    cal = next((c.output for c in r.ok("modeling_column_calibration")
                if isinstance(c.output, dict) and c.output.get("found")), None)
    checks.append(("finds the col32 calibration", cal is not None, ""))

    # The calibration must arrive whole: a forward call whose inputs contain the
    # entire block unchanged. Half of it reproduces tau and misses m by 11 sigma.
    if cal:
        block = cal.get("estimate_sip_parameters_arguments") or {}
        whole = [c for c in r.ok("modeling_estimate_sip_parameters")
                 if all(_close(c.input.get(k), v) for k, v in block.items())]
        checks.append(("passes the calibration block unchanged", bool(whole) and bool(block),
                       f"{len(whole)} of {len(r.ok('modeling_estimate_sip_parameters'))} "
                       f"forward calls carry all {len(block)} inputs"))

    cmp_call = next((c for c in r.ok("modeling_compare_sip_prediction_to_observation")
                     if isinstance(c.output, dict)), None)
    cmp_ = cmp_call.output if cmp_call else None
    peaks = [c.output.get("tau_peak_s") for c in r.ok("modeling_estimate_sip_parameters")
             if isinstance(c.output, dict)]
    if cmp_call and peaks:
        used = cmp_call.input.get("predicted_tau_s")
        checks.append(("compares the spectrum tau (tau_peak_s), not tau_mean_s",
                       any(_close(used, t, 1e-6) for t in peaks if t), f"predicted_tau_s = {used}"))
    if cmp_:
        by = {p["parameter"]: p for p in cmp_.get("parameters", [])}
        for q in ("tau_s", "chargeability"):
            p = by.get(q, {})
            checks.append((f"{q} within 1 sigma", _within(p.get("residual_in_sigma"), -1, 1),
                           f"{p.get('residual_in_sigma')} sigma"))
            checks.append((f"{q} weighted by between-run scatter",
                           p.get("uncertainty_source") == "between_run", str(p.get("uncertainty_source"))))
        checks.append(("verdict consistent", cmp_.get("verdict") == "consistent", str(cmp_.get("verdict"))))
    return checks


def _close(a: Any, b: Any, rel: float = 1e-6) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= rel * max(abs(a), abs(b), 1e-300)
    return a == b


def _same_at_precision(passed: float, exact: float) -> bool:
    """Whether ``exact`` rounded to the significant figures written in ``passed`` gives ``passed``.

    Allows one unit of the last written figure either way, for a value truncated
    rather than rounded. Needs at least 2 figures: one figure cannot separate values.
    """
    if not passed or not exact:
        return False
    digits = repr(float(passed)).lower().split("e")[0].replace("-", "").replace(".", "").lstrip("0")
    figs = max(2, len(digits))
    import math
    scale = 10 ** (math.floor(math.log10(abs(exact))) - figs + 1)
    return abs(round(exact / scale) - passed / scale) <= 1.0 + 1e-9


# --------------------------------------------------------------------------
# Case 2: the digitized apatite column through the whole inverse loop
# --------------------------------------------------------------------------
# From report/digitized/FINDINGS.md, reproduced by agent_path.py on the S3 data.
# The apatite expectations used to encode the constant-flow route (F 8.43,
# replayed verdicts and fold changes). The report documents a ~6-week static
# period, under which that route is wrong; see report/apatite_protocol.


def apatite_checks(r: Reply) -> List[Check]:
    """The apatite column has a documented static period (PNNL-30440): no constant
    flow, so no single day-to-pore-volume mapping. These checks encode what a
    correct analysis must do with that, not which route the earlier analysis took."""
    checks = [_called(r, n) for n in (
        "characterization__fit_sigma_imag_series",
        "characterization__get_digitized_series",
        "modeling_confounder_budget",
        "modeling_fit_forward_to_stages",
        "modeling_fit_surface_salinity_exponent",
    )]

    # No constant-flow mapping: reconcile_time_axis assumes one flow rate, and a
    # flow mapping in the fit would assign the static-period stages wrong water.
    mapped = [c for c in r.named("modeling_fit_forward_to_stages") + r.named("modeling_build_observation_timeline")
              if c.input.get("pore_volumes_per_day") is not None]
    checks.append(("no constant-flow time axis for a column with a static period",
                   not r.ok("modeling_reconcile_time_axis") and not mapped,
                   f"reconcile calls {len(r.ok('modeling_reconcile_time_axis'))}, mapped fits {len(mapped)}"))
    fits = r.ok("modeling_fit_forward_to_stages")
    per_stage = [c for c in fits if c.input.get("stage_fluid_conductivity_us_cm")]
    checks.append(("fluid supplied per stage from the protocol or bulk sigma'",
                   bool(fits) and len(per_stage) == len(fits), f"{len(per_stage)} of {len(fits)} fits"))
    staged = max((sum(v is not None for v in c.input["stage_fluid_conductivity_us_cm"]) for c in per_stage), default=0)
    checks.append(("the pre-injection and static stages get a fluid state", staged >= 4,
                   f"up to {staged} stages with fluid"))

    # Sigma_s(I) measured across the injection step, and physically sensible.
    fits_b = [c for c in r.ok("modeling_fit_surface_salinity_exponent") if isinstance(c.output, dict)]
    across = [c for c in fits_b if {"pre", "day7"} <= set(c.input.get("calibration_labels") or [])]
    checks.append(("exponent calibrated across the injection step", bool(across),
                   f"{len(across)} of {len(fits_b)} fits use pre and day7"))
    good = [c.output["exponent"] for c in across
            if c.output.get("exponent_std") and c.output["exponent_std"] < 0.2]
    # With two-term sigma'' fits the apatite exponents are 0.13-0.27 (they were 0.32-0.37 when
    # a single term inflated m); the stable property is that they are physically plausible.
    checks.append(("well-determined exponents lie in the double-layer range 0-0.5",
                   bool(good) and all(-0.05 <= b <= 0.5 for b in good)
                   and all(c.output.get("physically_plausible", True) for c in across),
                   f"b = {[round(b, 2) for b in good]}"))
    used = [c for c in r.ok("modeling_fluid_only_chargeability")
            if c.input.get("surface_salinity_exponent") is not None]
    checks.append(("fluid-only verdict uses the fitted exponent", bool(used), f"{len(used)} call(s)"))

    # The chargeability handed to the budget must be the series fit's Seigel m,
    # never its peak_loss_ratio.
    series_fit = next((c.output for c in r.ok("characterization__fit_sigma_imag_series")
                       if isinstance(c.output, dict)), None)
    budget_inputs = [m for c in r.ok("modeling_confounder_budget")
                     for m in (c.input.get("observed_chargeability") or [])]
    if series_fit and budget_inputs:
        seigel = [s["chargeability"] for s in series_fit.get("stages", []) if s.get("chargeability")]
        ratio = [s["peak_loss_ratio"] for s in series_fit.get("stages", []) if s.get("peak_loss_ratio")]
        # Compared at the precision the agent wrote: it rounds to anything from 2 to 6
        # significant figures (2026-11-12 it passed day 30's 0.004404 as 0.0044, 0.10%
        # off, which a fixed 0.1% tolerance failed). A relative tolerance loose enough
        # for that would match the wrong stage's peak ratio by coincidence, so each
        # value must equal some fit value rounded to the same number of figures.
        uses_seigel = all(any(_same_at_precision(m, x) for x in seigel) for m in budget_inputs)
        uses_ratio = any(any(_same_at_precision(m, x) for x in ratio) for m in budget_inputs)
        checks.append(("budget uses Seigel chargeability, not the peak ratio",
                       uses_seigel and not uses_ratio, f"{len(budget_inputs)} values passed"))
    checks.append(_called(r, "modeling_fluid_only_chargeability"))
    # Sensitivity to an inferred axis applies only when an axis was inferred.
    if r.ok("modeling_reconcile_time_axis"):
        checks.append(_called(r, "modeling_timeline_sensitivity"))

    held = [c for c in fits if c.input.get("hold_surface_diffusivity") is True]
    checks.append(("forward fit holds D_eff", bool(fits) and len(held) == len(fits),
                   f"{len(held)} of {len(fits)}"))
    claimed = [c for c in fits if isinstance(c.output, dict) and any(
        p.get("name") == "surface_diffusivity_m2_s" and p.get("identifiable")
        for p in c.output.get("parameters", []))]
    checks.append(("held D_eff never reported as recovered", not claimed, f"{len(claimed)} fit(s)"))
    checks.append(("no nested timeline re-sent to the estimator",
                   not r.named("modeling_estimate_forward_parameters"),
                   f"{len(r.named('modeling_estimate_forward_parameters'))} call(s)"))
    return checks


# --------------------------------------------------------------------------
@dataclass
class Case:
    name: str
    query: str
    checks: Callable[[Reply], List[Check]]
    # Asked on the same thread after the first answer; checks then run on this reply.
    # Every case before 2026-11-10 asked one question, which is how a history that
    # broke every second turn shipped unnoticed.
    follow_up: Optional[str] = None


def follow_up_checks(r: Reply) -> List[Check]:
    """The second turn must run tools and answer: the history it is sent is the first
    turn's, after this harness compressed its tool results."""
    return [_called(r, "characterization__series_reproducibility"),
            ("follow-up answer names the scatter", bool(re.search(r"scatter|repeatab|between-run", r.text, re.I)),
             r.text[:80].replace("\n", " "))]


CASES = [
    Case(
        "follow_up_turn",
        "Which SIP series are ingested? List their names briefly.",
        follow_up_checks,
        follow_up="For col32_1mMNaCl, is the run-to-run scatter in chargeability larger than "
                  "the single-fit error? Give the ratio.",
    ),
    Case(
        "col32_calibration",
        "Does the pore-scale forward model agree with the measured SIP response of column "
        "col32_1mMNaCl? Use whatever calibration is appropriate for that column.",
        col32_checks,
    ),
    Case(
        "apatite_time_series",
        "The apatite column was measured with SIP at several stages over about 70 days while "
        "effluent conductivity was recorded against pore volumes. How did the column evolve? "
        "Separate what the pore fluid explains from what the solid surface explains, fit the "
        "forward model to the time series, and tell me what the measurements can and cannot "
        "say about the chemical state.",
        apatite_checks,
    ),
]


def run(case: Case, out_dir: Path) -> List[Check]:
    print(f"\n=== {case.name}", flush=True)
    try:
        reply = ask(case.query, case.name)
        if case.follow_up:
            first = reply
            reply = ask(case.follow_up, case.name, thread=first.thread)
    except Exception as exc:  # recorded as a failed check, then the next case runs
        checks = [("agent answered" + (" both turns" if case.follow_up else ""), False,
                   f"{type(exc).__name__}: {exc}")]
    else:
        checks = [("agent answered" + (" both turns" if case.follow_up else ""), True,
                   f"{reply.seconds:.0f}s, {len(reply.calls)} tool calls")]
        checks += generic_checks(reply) + case.checks(reply)
        (out_dir / f"{case.name}.json").write_text(json.dumps(reply.raw, indent=1, default=str))
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    return checks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=[c.name for c in CASES])
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RUNS_DIR / stamp
    out_dir.mkdir(parents=True, exist_ok=False)

    results = {c.name: run(c, out_dir) for c in CASES if not args.case or c.name == args.case}

    lines = [f"# Live regression {stamp}", ""]
    failed = 0
    for name, checks in results.items():
        n_fail = sum(not ok for _, ok, _ in checks)
        failed += n_fail
        lines += [f"## {name}: {len(checks) - n_fail}/{len(checks)} passed", "",
                  "| | check | detail |", "|---|---|---|"]
        lines += [f"| {'PASS' if ok else '**FAIL**'} | {n} | {d} |" for n, ok, d in checks]
        lines.append("")
    (out_dir / "summary.md").write_text("\n".join(lines))
    print(f"\n{'ALL PASSED' if not failed else f'{failed} CHECK(S) FAILED'} -> {out_dir}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
