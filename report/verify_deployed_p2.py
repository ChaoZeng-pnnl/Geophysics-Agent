#!/usr/bin/env python3
"""Call the deployed tool services directly and check the P2 fixes are live.

Run with the Agentic-systems venv, which already has langchain-mcp-adapters:

    cd Agentic-systems
    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib \
      ./.venv/bin/python ../report/verify_deployed_p2.py

Checks, in the order they appear:
  1. couple_phreeqc_to_sip reports volume_fraction_uncapped / _capped.
  2. An input past the pore volume is refused instead of capped silently.
  3. The fluid chemistry is required and its provenance recorded.
  4. auto_select_cole_cole_model reports max_elements_requested / _considered.
It does NOT try to trip the PHREEQC timeout: firing it needs a pathological
solve, and the budget being in effect is checked from the task definition
instead.
"""
import asyncio
import json
import sys

BASE = "https://geophysics.pnnl.gov"
SERVERS = {
    "modeling": {"url": f"{BASE}/sip-model/", "transport": "streamable_http"},
    "characterization": {"url": f"{BASE}/sip-char/", "transport": "streamable_http"},
}

COUPLING_ARGS = dict(
    mineral="Mackinawite",
    moles_precipitated_mol_l=8.95e-05,
    baseline_pore_radius_m=1e-5,
    baseline_pore_radius_std_m=3e-6,
    baseline_porosity=0.35,
    # PHREEQC's values for 1 mM NaCl, which is what col32 actually runs in. The
    # tool used to default these to 0.1 S/m and 0.01 mol/L.
    fluid_conductivity_sm=0.0123,
    ionic_strength_mol_l=1e-3,
    fluid_chemistry_source="phreeqc_derived",
)


def _payload(result):
    """Pull the structured dict out of whatever the adapter returns."""
    if isinstance(result, dict):
        return result
    for attr in ("structured_content", "artifact", "content"):
        value = getattr(result, attr, None)
        if isinstance(value, dict):
            return value
    if isinstance(result, (list, tuple)) and result:
        return _payload(result[0])
    if isinstance(result, str):
        try:
            return json.loads(result)
        except ValueError:
            return {"_raw": result}
    return {"_raw": str(result)}


async def main() -> int:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(SERVERS)
    tools = {t.name: t for t in await client.get_tools()}
    print(f"tools reachable: {len(tools)}")

    failures = []

    def check(label, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}")
        if not ok:
            failures.append(label)

    # 1 + 2: the volume-fraction cap
    couple = tools.get("modeling_couple_phreeqc_to_sip")
    if couple is None:
        check("modeling_couple_phreeqc_to_sip is exposed", False, "tool not found")
    else:
        out = _payload(await couple.ainvoke(COUPLING_ARGS))
        check("volume_fraction_uncapped is reported",
              "volume_fraction_uncapped" in out, str(out.get("volume_fraction_uncapped")))
        check("volume_fraction_capped is reported",
              "volume_fraction_capped" in out, str(out.get("volume_fraction_capped")))
        check("an ordinary amount is not capped",
              out.get("volume_fraction_capped") is False)

        impossible = dict(COUPLING_ARGS, moles_precipitated_mol_l=8.95e-05 * 1e6)
        try:
            bad = _payload(await couple.ainvoke(impossible))
            text = json.dumps(bad)
            check("an impossible amount is refused, not capped",
                  "more than the pore volume" in text, text[:160])
        except Exception as exc:
            check("an impossible amount is refused, not capped",
                  "more than the pore volume" in str(exc), str(exc)[:160])

    # 2b: the fluid chemistry must be required and recorded. Expected to FAIL
    # until the 2026-11-04 change is deployed -- that is the point: the same
    # negative control as the volume-fraction check above.
    if couple is not None:
        check("fluid_chemistry_source is recorded",
              out.get("fluid_chemistry_source") == "phreeqc_derived",
              str(out.get("fluid_chemistry_source")))
        check("the fluid values used are reported back",
              out.get("fluid_conductivity_sm_used") == 0.0123
              and out.get("ionic_strength_mol_l_used") == 1e-3,
              f"{out.get('fluid_conductivity_sm_used')}, {out.get('ionic_strength_mol_l_used')}")

        no_fluid = {k: v for k, v in COUPLING_ARGS.items()
                    if k not in ("fluid_conductivity_sm", "ionic_strength_mol_l")}
        try:
            bare = _payload(await couple.ainvoke(no_fluid))
            text = json.dumps(bare)
            check("omitting the fluid chemistry is refused, not defaulted",
                  "is required" in text, text[:160])
        except Exception as exc:
            check("omitting the fluid chemistry is refused, not defaulted",
                  "is required" in str(exc), str(exc)[:160])

    # 3: the model-order guard
    auto = tools.get("characterization__auto_select_cole_cole_model")
    if auto is None:
        check("characterization__auto_select_cole_cole_model is exposed", False,
              "tool not found")
    else:
        out = _payload(await auto.ainvoke(
            {"series": "col32_1mMNaCl", "max_elements": 3, "geometric_factor_cm": 2.85}
        ))
        check("max_elements_requested is reported",
              "max_elements_requested" in out, str(out.get("max_elements_requested")))
        check("max_elements_considered is reported",
              "max_elements_considered" in out, str(out.get("max_elements_considered")))
        considered = out.get("max_elements_considered")
        selected = out.get("selected_n_elements")
        if isinstance(considered, int) and isinstance(selected, int):
            check("the selected order is within what was considered",
                  selected <= considered, f"selected {selected} of {considered}")

    print("----")
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        return 1
    print("all deployed checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
