# Chao_TEST code review and test run — 2026-11-03

Scope: the six services under `Chao_TEST` (Agentic-systems, Characterization-tool,
Modeling-tool, rag-tool, ETL-tool, frontend) plus `infra-cdk`, reviewed against
`AGENT/CLAUDE.md`. Everything below was verified by running it — locally and
against the live deployment at `https://geophysics.pnnl.gov`.

## Deployment status — 2026-11-03

**The agent is back up.** `sip-agent-dev` is on task definition revision 5,
running image `sha256:5feb9a81…` (tags `latest` and `fix-model-id-20261103`),
rollout `COMPLETED`, 1/1 tasks. A live `/agent/query` that returned the
end-of-life error before now answers: it called
`characterization__list_datasets`, read the S3 store and tabulated 5 series.
Rollback is the retained previous digest `sha256:3f4b90b7…`.

**The modeling service is deployed too.** `sip-model-tool-dev` is running image
`sha256:172b9cf6…` (tags `latest` and `fix-amounts-20261103`), rollout
`COMPLETED`, 1/1. Shipped with `aws ecs update-service --force-new-deployment`,
the command the repo's own `deploy-ecs` CI stage runs, because this stack has no
template change — `cdk deploy` would have been a no-op and left the old image
running. Rollback digest `sha256:6869038d…` is retained.

Verified on the live service, same call that was wrong before:

| | before | after |
|---|---|---|
| Mackinawite | 2.758724e-02 mol/L | **2.758724e-05 mol/L** |
| Fe inventory (5 mg/L) | 8.953e-05 mol/L | 8.953e-05 mol/L |
| Calcite | `0.0` | **`null`** |
| `minerals_not_tracked` | field absent | `['Calcite']` |

And end-to-end through the agent, which called
`simulate_equilibrium_precipitation` then `couple_phreeqc_to_sip` and reported
"Mackinawite 2.76e-05 mol/L, quantified: Yes / Calcite: no value (null),
quantified: **No** — this is not a finding of zero precipitation", concluding
that 27.6 µmol/L is "far too little to shift a SIP spectrum" at a volume
fraction of 1.6e-06. That is the verdict the 1000x error inverted, and the
distinction between "none" and "not counted" is the one the false zero erased.

### One more issue, surfaced by that run

Allowing `['Mackinawite', 'Calcite']` together leaves the final Mackinawite SI
at **+4.86**, not ~0 — the agent flagged it unprompted and declined to treat
the amount as a clean equilibrium endpoint. The cause is the per-mineral
sequential `equalize()` loop (`phreeqc_tools.py:308`): a phase equilibrated
early can be driven back into supersaturation by a later phase's effect on pH,
and the amount recorded for it is then neither the equilibrium amount nor a
kinetic one. The tool reports no signal that this happened. Worth either
equilibrating the allowed set jointly, or checking each final SI and flagging
any that did not land near zero. Not fixed.

Deploying the agent needed the image rebuilt first, not just the stack: the old
image's `models.py` does `float(os.getenv("MODEL_TEMPERATURE", "0"))`, so the
`MODEL_TEMPERATURE=""` the new stack sets would raise `ValueError` at import.
Confirmed by booting the old image by digest under the new env — it exits 1.
A stack-only deploy would have turned a failing agent into a crash loop.

---

## Status — three fixes applied

All three P0s below are fixed in the working tree. Tests: **147 pass** (was 138;
the nine new ones are a `tests/` directory for Modeling-tool, which had none).

| Fix | Files |
|---|---|
| Model id pinned; stale fallback removed | `Agentic-systems/utilities/models.py`, `infra-cdk/config.py`, `Agentic-systems/.env.example` |
| mmol/kgw → mol/L conversion | `Modeling-tool/tools/phreeqc_tools.py` |
| Untracked minerals report `None`, not `0.0` | `Modeling-tool/tools/phreeqc_tools.py`, `Modeling-tool/src/schema.py` |
| Regression tests for both numerical bugs | `Modeling-tool/tests/test_precipitation_amounts.py` (new) |

The new tests were checked against the bugs: reintroducing the two one-line
defects makes 7 of the 9 fail; restoring the fixes makes them pass.

Two things are **not** done:

- **Nothing is deployed.** The agent stays down until `infra-cdk` is deployed.
  The model id is now confirmed against account 096429910977 in us-west-2:
  `us.anthropic.claude-sonnet-5-5` is ACTIVE as a cross-region inference
  profile, and a live Converse call through the exact `ChatBedrockConverse`
  object `models.py` builds returned a reply and a correctly-formed tool call —
  which is the part that matters, since the agent is entirely tool-driven. The
  retired id reproduces the production error verbatim
  (`ResourceNotFoundException: This model version has reached the end of its
  life`), and `us.anthropic.claude-sonnet-4-20250514-v1:0` no longer exists as a
  US profile in this account at all.
- ~~**The P1/P2 items below are untouched**~~ — superseded. The five P1s and all
  six remaining P2s were fixed later the same day; see the P1 and P2 sections.
  The P1 fixes are deployed, the P2 fixes are not.

While fixing the model id I found one more thing that would have broken the
replacement: `models.py` sent `temperature=0`, and Claude 5.x rejects it.
Confirmed live against the account — the same request that succeeds without it
comes back `ValidationException: `temperature` is deprecated for this model`.
Temperature is now sent only when `MODEL_TEMPERATURE` holds a value, and the
deployed env sets it empty, so the new id works rather than trading a
`ResourceNotFoundException` for a `ValidationException` on every query.

---

## What passes

**Local tests — 138 passed, 0 failed.**

| Suite | Result |
|---|---|
| Characterization-tool | 49 passed (118 s) |
| ETL-tool | 33 passed (69 s) |
| Agentic-systems | 40 passed (8.5 s) |
| frontend | 16 passed (57 s) |
| Modeling-tool | no tests (imports OK) |
| rag-tool | no tests (imports OK) |

`pytest` was missing from the Agentic-systems and frontend venvs; I installed it
there (test-only dependency, nothing else changed).

**Local end-to-end run.** Ingested `rawdata/test1/*.csv` through `etl.cli` into a
scratch store (3 runs, series `col32_1mMNaCl`), then ran the characterization
tools against it: KK check passed 31/31 points over 0.01–10 000 Hz, a 2-element
Cole-Cole fit returned physical parameters with 1σ standard errors and no
bound flags, and feature extraction returned conductivity with
`geometric_factor_source: "supplied as k in cm"` for k = 2.85 cm.

**Deployed stack — healthy except the model.** `/agent/health` 200;
`/sip-frontend/` 200; all three MCP servers reachable over the ALB and serving
24 tools (14 characterization, 7 modeling, 3 RAG). Live calls against the
deployment returned: `list_datasets` → 3 series / 21 runs from the S3 processed
store; `fit_series` on `col32_1mMNaCl` → 3/3 runs fitted, Pelton parameters with
standard errors, `rho_dc_ohm_m` consistent with ρ = k·R; `run_phreeqc_speciation`
→ SI values from the in-container PHREEQC; `search_hybrid` → ranked chunks with
figure summaries from AOSS.

Code quality is high throughout: no bare `except`, no HTTP call without a
timeout, schemas documented, and comments that state limitations honestly rather
than hiding them.

---

## P0 — the deployed agent is down

**Every query to the deployed agent fails.** Live request:

```
POST /agent/query → HTTP 200
{"error":"500 Internal Server Error",
 "message":"Agent invocation failed (ResourceNotFoundException).",
 "details":"... Converse operation: This model version has reached the end of
            its life."}
```

Root cause: `SipAgentBackendConfig.CONTAINER_ENV` (`infra-cdk/config.py:211`)
never sets `LLM_MODEL_NAME`, so the task falls back to the hardcoded default in
`Agentic-systems/utilities/models.py:20` —
`us.anthropic.claude-sonnet-4-20250514-v1:0` — which Bedrock has retired.

Fix: set `LLM_MODEL_NAME` explicitly in `CONTAINER_ENV` and redeploy. The
current Claude generation is Sonnet 5.5 / Opus 5.5; Bedrock ids carry an
`anthropic.` prefix and cross-region inference profiles a further `us.` prefix,
so take the exact string from the account rather than writing it by hand:

```bash
aws bedrock list-inference-profiles --region us-west-2 --profile geophysics-admin
```

Note the failure arrives as HTTP 200 with an `Error` body. The frontend handles
that case explicitly (`frontend/services/api_client.py:127`), so the UI shows a
real error — but any other client that branches on status code sees success.

---

## P0 — two wrong numbers out of the modeling tool

Both live in `Modeling-tool/tools/phreeqc_tools.py`, which has no test coverage.

### 1. `amounts_precipitated_mol_L` is 1000× too large

`simulate_equilibrium_precipitation` recovers precipitated moles from
`sol.total("Fe")` / `sol.total("S")` (lines 311–337). phreeqpython's `total()`
returns **mmol/kgw**, not mol/kgw. Measured:

```
5 mg/L Fe(2)  →  sol.total("Fe") = 0.08953      (mmol/kgw)
                 true molarity   = 8.953e-05 mol/L
```

So a run with 5 mg/L Fe reports `Mackinawite: 0.0276 mol/L` — about 300× more
iron than the solution contains.

It is not cosmetic: `couple_phreeqc_to_sip` turns that number into a pore
volume fraction and then into a predicted SIP shift, and the error flips the
scientific conclusion.

| `moles_precipitated_mol_l` | Vf | verdict |
|---|---|---|
| 0.0276 (as the tool reports it) | 1.6e-03 | "predicts Δlog₁₀τ = −0.001 decades" |
| 2.76e-05 (true value) | 1.6e-06 | "too small to detectably shift the SIP response" |

Fix: convert mmol → mol at the mass-balance step, and pin it with a test
(5 mg/L Fe must yield ≤ 8.96e-05 mol/L).

### 2. Precipitation of non-Fe/S minerals is silently reported as zero

`mol_precip` is derived only from Fe (via `_MINERAL_FE_STOICH`) or, as a
fallback, S. A mineral limited by any other element gets `0.0` — not `None`, not
a flag. Measured, with Calcite explicitly allowed:

```
simulate_equilibrium_precipitation(ph=8.5, ca_mg_l=400,
    alkalinity_mg_l_as_caco3=500, minerals_to_allow=['Calcite'])

amounts_precipitated_mol_L : {'Calcite': 0.0}      ← reported
final SI(Calcite)          : 0.0                   ← it did precipitate
ionic strength             : 0.0217 → 0.0161       ← 26% drop
```

The model precipitated calcite to saturation and the tool reports none. Fix:
track each mineral's own limiting element, or return `None` with an explicit
`amount_not_tracked` flag. A false zero is worse than a missing value.

---

## P1 — all five fixed and deployed, 2026-11-03

Three images rebuilt, pushed and deployed (`sip-agent-dev`, `sip-char-tool-dev`,
`sip-model-tool-dev`, all `COMPLETED` 1/1). Verified on the live services: the
modeling result carries `minerals_not_at_equilibrium: [('Mackinawite', 4.8553)]`,
`Calcite: None` and `ionic_strength_change_pct` with the old field gone; a
characterization fit against the real S3 data reports `geometric_factor_cm`,
its source and the warnings list, and `run_kk_check` reports a cell constant at
all for the first time. An agent query returned five tool calls each with a
populated output, which is what shows the artifact-store dedupe did not break
the round-trip. Tests: **193 pass** (was 147).

Rollback digests (this morning's images): agent `sha256:5feb9a81…`,
characterization `sha256:2a323c93…`, modeling `sha256:172b9cf6…`.

### A regression the model switch caused, found by reading the live answer

The deployed `reply.text` came back as `[{'type': 'reasoning_content', …
'signature': 'CAQSuQ…'}, {'type': 'text', 'text': 'I fitted a…`. Claude 5.x
returns content as a list of blocks — an empty reasoning block carrying a ~1 kB
base64 signature, then the answer — and `main.py` did `str(msg.content)`. The
frontend markdown-renders that string, so every user would have read a Python
list repr and a base64 blob above the answer. Nothing errored and every other
check passed; only looking at the text showed it.

Fixed with `message_text` in `utilities/tools_result_parsing.py`, which joins
text blocks only, plus a guard so a tool-calling turn's empty text cannot
overwrite a real answer. Nine tests pin it. Rebuilt and redeployed; the live
answer is now clean prose.

| Finding | Fix | Tests |
|---|---|---|
| 1. Skipped minerals never reach the caller | `_compute_si_list` returns the failures too; `saturation_indices_unavailable` on both PHREEQC results, each with a reason | `test_absent_results.py` |
| 2. `fluid_conductivity_change_pct` mislabelled | renamed `ionic_strength_change_pct`, documented as a proxy with no ion mobilities in it | same |
| 3. Cell-constant warnings discarded | `geometric_factor_warnings` on all seven geometry-bearing results, wired through every tool | `test_geometry_warning_propagation.py` |
| 4. Artifact store unbounded, double-stored | per-thread and per-process caps with oldest-first eviction; an identical result returns the first copy | `test_artifact_store_bounds.py` |
| 5. Cross-thread artifact fallback | narrowed to the sandbox placeholder thread only | same |
| plus: sequential `equalize` | `minerals_not_at_equilibrium` names any allowed phase left above SI ≈ 0 | `test_absent_results.py` |

Two notes on judgement calls:

- **The reason labels are weaker than I first wrote them.** I had
  `absent_from_database` vs `not_computable`, but phreeqpython's `si()` returns
  a sentinel rather than raising for an undefined phase, so that branch never
  fires and the two causes are indistinguishable there. The labels are now
  `no_value_returned` / `engine_error`, and the field says that
  `minerals_skipped` is the authoritative database-presence signal, because
  `equalize()` *does* raise.
- **The cross-thread fallback was kept, not removed.** It exists because the
  sandbox tools take `thread_id` from the model and it defaults to
  `shared-session-id`; removing it outright would break every artifact push.
  Only that placeholder now searches across threads. All 40 pre-existing
  agent tests, including the ones that pin the placeholder behaviour, still
  pass.

Each fix was checked against its bug by reintroducing the defect: 7 of the
artifact tests fail without the three artifact-store changes, and the file was
restored byte-identical afterwards.

---

## P1 — the original findings

1. **Skipped minerals never reach the caller.** `_compute_si_list` drops any
   mineral whose SI cannot be computed (`except Exception: continue`, line 128)
   and `PhreeqcSpeciationResult` has no field recording it.
   `simulate_equilibrium_precipitation` does compute `skipped_minerals` and
   `available_minerals` (lines 304–323) but puts neither in the result —
   `skipped_minerals` only reaches a `warnings.warn`, which is invisible in ECS,
   and `available_minerals` is never read at all. The agent prompt correctly
   insists that a missing SI is not evidence of undersaturation; the data it
   would need to say so is not in the schema.

2. **`fluid_conductivity_change_pct` is not a conductivity change.** It is the
   percent change in ionic strength (line 367 says so in a comment); the schema
   description the model reads says "% change in calculated fluid conductivity"
   (`Modeling-tool/src/schema.py:56`). Rename it, or state the proxy in the
   field description.

3. **Cell-constant warnings are discarded.** `resolve_geometric_factor` raises a
   warning when a supplied k disagrees with the one recorded at upload — the
   exact k² mistake the module exists to prevent
   (`Characterization-tool/tools/_geometry.py:90`). No result schema carries it.
   The only consumer is `sip_features`' local metadata JSON
   (`tools/sip_features.py:92`), which that schema documents as `None` in the
   deployed service. In production the warning is thrown away.

4. **Artifact store grows without bound, and stores everything twice.** Every
   tool result is deep-copied into `ArtifactManager` by the capture callback
   (`artifact_manager.py:243`) and then again by the compression pass
   (`geophysics_agent.py:235`). Nothing evicts: no TTL, no cap, no
   per-thread clear on the request path. In a long-lived ECS task this is a
   steady leak proportional to traffic.

5. **Cross-thread artifact fallback.** When a thread's bucket is empty, `_get`,
   `resolve_ref` and `list_refs` fall back to *every* thread's artifacts
   (`artifact_manager.py:94`, `:125`, `:165`). It is deliberate and documented,
   but in a multi-user service it means one session can read another's tool
   output and `list_refs` can enumerate it.

---

## P2 — smaller things (all closed and deployed)

### Deployment — 2026-11-03

All three services are running the P2 images, `COMPLETED` 1/1:

| Service | New digest (`p2-20261103`, `latest`) | Rollback |
|---|---|---|
| `sip-agent-dev` | `sha256:174baa2e…` | `sha256:cfc4321e…` |
| `sip-char-tool-dev` | `sha256:6a54ab2c…` | `sha256:0c4efbe4…` |
| `sip-model-tool-dev` | `sha256:8b543cd4…` | `sha256:1679115a…` |

The agent and characterization services took `force-new-deployment`, since
neither has a template change. The modeling service went through `cdk deploy`
because `PHREEQC_TIMEOUT_S` is new: a `force-new-deployment` would have shipped
the code and left the task definition without it. The `cdk diff` was exactly
that one env var plus the task-definition revision — no IAM or security-group
change — and `PHREEQC_TIMEOUT_S=60` is confirmed present on revision 2 of
`sipmodeltooldevTaskDef1C62F8AC`.

`report/verify_deployed_p2.py` calls the deployed tool services over MCP and
checks the three externally observable fixes. It was run against the **old**
deployment first, as a negative control, where all six checks failed — and the
clearest of them is the defect itself:

| | before | after |
|---|---|---|
| 89.5 mol/L Mackinawite, porosity 0.35 | `volume_fraction_computed: 0.99` | **refused**: "fills 5.22 of a pore space of porosity 0.35 — more than the pore volume" |
| `volume_fraction_uncapped` | field absent | `5.22e-06` for a realistic amount |
| `volume_fraction_capped` | field absent | `False` |
| `max_elements_requested` / `_considered` | fields absent | `3` / `3` |

All seven checks pass against the new deployment.

End to end through the agent, asked which orders were considered versus
requested, it answered in prose (no repr, no signature blob) and read the new
fields correctly: "You requested `max_elements=4`, and the tool reports
`max_elements_considered=4`. Orders 1, 2, 3 and 4 were all fitted… No order was
skipped." 62 KK-valid points support far more than 4 elements, so no reduction
was expected and none was reported — the field says what happened rather than
implying a cap that did not apply.

The PHREEQC budget is **not** verified behaviourally. Firing it needs a
pathological solve that cannot be provoked on demand, so what is confirmed is
that the budget is in effect (60 s, in the task definition and returned by
`_timeout_s()` inside the running image), not that a timeout has been observed.

### The findings

Seven items were listed. Six are fixed here; the seventh
(`KkCheckResult` carrying no cell constant) was closed by the P1 geometry work,
which added `geometric_factor_cm`, `_source` and `_warnings` to all seven
geometry-bearing models.

**Tests: 240 pass** (was 193; Agentic-systems 74, Modeling-tool 44,
Characterization-tool 73, ETL-tool 33, frontend 16). Each fix was checked
against its own defect: `report/mutation_check.py` reintroduces eight of them,
requires the new tests to fail, then restores every source file and verifies
the restoration by md5. All eight are caught.

The harness earned a note of its own. Its first version returned pytest's raw
exit code and treated anything non-zero as "caught" — so when one test file was
missing (the heredoc that should have written it died when `/` filled), pytest
exited 4 and two mutations were reported as caught by a file that did not
exist. It now runs every test file unmutated first and refuses to proceed
unless the baseline passes, and it distinguishes "the test failed" from "the
test never ran".

| # | Finding | Fix | Tests |
|---|---|---|---|
| 1 | `_sanitize_messages` substituted `content=""` for empty content, so the Bedrock rejection it existed to prevent still happened | Non-empty placeholder that distinguishes *no output* from *no result*; substitution logged | `test_sanitize_and_tracing.py` (11) |
| 2 | `except Exception: pass` around the Langfuse import — tracing could vanish silently | Still non-fatal, now logs type, message and traceback | same file |
| 3 | `min(volume_fraction, 0.99)` reported a capped number as though it had been computed | Raises above 1.0; records `volume_fraction_uncapped` / `_capped` and a limitation line when the cap bites | `test_volume_fraction_cap.py` (10) |
| 4 | `auto_select_cole_cole_model` fitted orders the KK window could not support, which then competed on BIC | Capped at `len(freq)//4`, raises if not even one element fits, reports `max_elements_requested` / `_considered` | `test_model_order_guard.py` (10) |
| 5 | No timeout on PHREEQC (CLAUDE.md requires one) | `PHREEQC_TIMEOUT_S`, default 60 s, pinned at 60 in the task definition; checked between engine calls, error names the stage | `test_phreeqc_timeout.py` (14) |
| 6 | Tool-name drift in the system prompt | Prefixes stated where the families are introduced; four bare names corrected, including three in the fitting tools' own error strings | — |

Two of these deserve more than a line.

**Item 3: a correction to this review.** The P2 entry above originally said the
clamp "is what kept the 1000× error from ever looking impossible". That is
wrong, and writing a test for it is what showed me. At these concentrations the
1000× error took Mackinawite to 2.76e-02 mol/L — a volume fraction of ~1.6e-03
at porosity 0.35, three orders of magnitude below the 0.99 cap. The cap never
fired and masked nothing; the mass balance was the only thing that could have
caught that bug, and did. The defect that remains is narrower and still real:
the cap reported a capped number as though it had been computed. Reaching it
takes an input wrong by ~1e6, or a porosity entered an order of magnitude too
low, and the tests cover both. The claim is also corrected in the two test
docstrings that had repeated it.

**Item 5 is narrower than "a timeout".** phreeqpython drives the engine
in-process and the solver holds the GIL, so there is no subprocess to kill and
nothing in Python runs during one solve. The budget is enforced between engine
calls — the dozens of `equalize`/`total`/`si` calls a run makes — which is where
these calls actually spend their time. It cannot interrupt a single hung solve,
and the code comment, the error message and a test all say so rather than
implying a guarantee that is not there.

### What this round cost in time, and why

Two of my own mistakes, both caught by the tests rather than by review:

- The first version of the PHREEQC test asserted that a 1 ms budget must fire.
  It did not: with the engine cached across a session, a warm `add_solution`
  plus ten `si()` calls finishes inside a millisecond. Replaced with a deadline
  forced into the past, so the assertion no longer depends on solver speed.
- The replacement shifted the start time by a fixed 10 s against a 60 s budget,
  which does not expire it — three tests failed. Now relative to the budget.

Also worth recording: `/` on the login node filled completely mid-round, which
stops Claude Code's Bash tool outright (it needs a capture file on that volume).
`podman system prune` reclaimed 47.5 GB but on `/scratch`, where the rootless
store lives — `/` never moved, and the 24 GB unaccounted for there is not this
project's. `report/run_all_tests.sh` and `report/mutation_check.py` exist partly
so the whole suite can be run from a plain terminal when that happens again.

---

## Against CLAUDE.md

- *"Add tests for every major tool"* — Modeling-tool and rag-tool have **no
  tests**, and that is precisely where both P0 numerical bugs sit.
- *"v0.3 Evaluation Rule"* — there is no RAG retrieval evaluation set, no SIP
  fitting benchmark, no PHREEQC benchmark and no full-workflow regression test
  anywhere in the tree.
- *"Never allow silent failures"*, *"Do not silently remove outliers"*,
  *"PHREEQC calls must include timeout"* — the deviations are listed above.
- Honoured well: no bare `except`, raw data immutable (ETL writes append-only
  partitions), frequency exclusions recorded as `FrequencyExclusion`,
  uncertainties reported with an explicit `uncertainties_reported` flag, bound
  proximity surfaced as review items, and the scientific guardrails are written
  into both the prompt and the schemas.

## Suggested order

1. `LLM_MODEL_NAME` in `CONTAINER_ENV` → redeploy. The agent is unusable until
   this lands.
2. The mmol→mol fix and the non-Fe/S zero, each with a test. A wrong number that
   changes a conclusion is worse than an outage.
3. A `tests/` directory for Modeling-tool covering the PHREEQC and coupling
   tools, then the P1 schema gaps.

---

## Follow-up, 2026-11-04 — the fluid chemistry was defaulted

Found while answering "what scientific tool is missing": nothing was missing at
the point that mattered. `couple_phreeqc_to_sip` declared

```python
fluid_conductivity_sm: float = 0.1,
ionic_strength_mol_l: float = 0.01,
```

so a caller that never mentioned the pore water still got a prediction, computed
from water that is not in any of these columns, with nothing in the result saying
where the numbers came from. Same defect class as the 0.99 clamp and the mmol/mol
error: a confidently wrong number with no provenance.

### What the defaults were worth

PHREEQC's own specific conductance for the electrolytes this repository actually
measures, against the removed defaults:

| Series (in `rawdata/`) | σ_w | I | Old default |
|---|---|---|---|
| `col32_1mMNaCl` | 0.0123 S/m (123 µS/cm) | 0.001 mol/L | 0.1 S/m, 0.01 mol/L |
| `col2_10mMNaCl`, `col11_10mMNaCl` | 0.1176 S/m (1176 µS/cm) | 0.010 mol/L | 0.1 S/m, 0.01 mol/L |

The default was near-right for the 10 mM series and a factor of 8–10 out for the
1 mM series, which is the worst arrangement available: right often enough not to
be noticed.

Where the error lands is not where you would look for it. Cole-Cole τ is set by
pore geometry and ion diffusivity and does not move with σ_w at all — 0.041705 s
for all three cases — so the headline relaxation time looked correct whatever
water was claimed. Baseline chargeability does move:

| Fluid | σ_w (S/m) | baseline m |
|---|---|---|
| 1 mM NaCl (true) | 0.0123 | **0.0402** |
| old default | 0.1000 | 0.0160 |
| 10 mM NaCl (true) | 0.1176 | 0.0137 |

`_M_MIN_IP = 0.02` in `sip_mechanistic.py` is this module's own boundary for a
meaningful IP signal, and it sits between the true 1 mM value and the defaulted
one. Stated precisely, because the looser version of this claim is wrong: the
code applies that threshold to the *observed* chargeability in
`interpret_sip_mechanism`, not to the modelled one, so a wrong σ_w does not by
itself flip a coded verdict. What it does is put the modelled baseline on the
wrong side of the module's own meaningfulness threshold, so a modelled-against-
observed comparison on a 1 mM column is read the wrong way round.

### The fix

- `fluid_conductivity_sm` and `ionic_strength_mol_l` are now required and must be
  positive in **all three** tools that take a pore fluid — `couple_phreeqc_to_sip`,
  `estimate_sip_parameters` and `simulate_mineral_precipitation_effect`. All three
  defaulted it and all three are registered MCP tools the agent can call directly,
  so fixing only the coupling tool would have left two doors to the same number.
  One shared `require_fluid_chemistry` helper carries the rule and the message.
  The error names `simulate_equilibrium_precipitation`'s `final_aqueous_state` as
  where to get the values.
- `AqueousState` gained `specific_conductance_uS_cm` and `fluid_conductivity_S_m`,
  read from phreeqpython's `Solution.sc` — which was present and unused
  (`grep '\.sc\b'` over `tools/` and `src/`: no hits). The S/m form is supplied
  already converted because that conversion is where unit errors enter.
- `SipGeochemCouplingResult` gained `fluid_conductivity_sm_used`,
  `ionic_strength_mol_l_used` and `fluid_chemistry_source`
  (`measured` | `phreeqc_derived` | `nominal` | `unspecified`), each adding a
  limitation that says what kind of number it is. `phreeqc_derived` states
  explicitly that it models the influent, not the water in the column.
- Agent prompt: where to get the two values, and that fluid conductivity is an
  unruled-out alternative explanation for any temporal change.

34 tests in `Modeling-tool/tests/test_fluid_chemistry_provenance.py` (80 in the
Modeling suite, 74 in Agentic-systems); 5 new mutations in
`report/mutation_check.py`.

### What is still missing, and is not code

`rawdata/` holds three series, all PSIP sweeps. There is no monitoring sheet, and
the PSIP files carry no fluid conductivity and no temperature. The ETL is ready
for one — `_UNIT_PATTERNS` already recognises `_mS_cm`, `_uS_cm` and `_S_m`, and
names `fluid_conductivity_mS_cm` as the convention — and nothing has ever
arrived. PHREEQC's σ_w is a model of the influent; it cannot detect conductivity
drift along a run, which is the main alternative explanation for a changing SIP
response. Separating surface from bulk conduction (formation factor, σ_surface,
normalised chargeability) needs a measured effluent conductivity and temperature
at each sweep. That is a request to whoever runs the columns, not a tool.

### Deployed, 2026-11-04

Commit `3ff7c48`. Code-only change, so `force-new-deployment` on each service
rather than `cdk deploy` — the task definitions are unchanged revisions
(`sipmodeltooldevTaskDef:2`, `sipagentdevTaskDef:5`) and still carry
`PHREEQC_TIMEOUT_S=60`, `LLM_MODEL_NAME` and `AGENT_RECURSION_LIMIT`.

| | |
|---|---|
| `sip-modeling-tool:latest` | pushed 11:47:03, 729 MB |
| `sip-agent-backend:latest` | pushed 11:47:13, 129 MB |
| `sip-model-tool-dev` | rollout COMPLETED |
| `sip-agent-dev` | rollout COMPLETED, `/agent/health` 200 |
| `sip-char-tool-dev` | untouched |

`verify_deployed_p2.py` against the live services: 10/10 pass, 21 tools
reachable. The two that matter here:

```
PASS  fluid_chemistry_source is recorded — phreeqc_derived
PASS  omitting the fluid chemistry is refused, not defaulted —
      fluid_conductivity_sm is required; these tools no longer substitute
      a default for it.
```

One gap in the record, stated rather than papered over: unlike the P2 round,
there is **no before/after pair** for these three checks. They were written as a
negative control and should have been run against the old deployment first; the
rollout was already in flight when that was noticed, so all that can be shown is
that they pass now.
