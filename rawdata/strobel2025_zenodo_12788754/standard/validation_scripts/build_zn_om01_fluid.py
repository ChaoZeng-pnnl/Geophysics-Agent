"""Write the OM01 ZnBr2 inflow and outflow sheets as standard monitoring files.

Source: Geochem_data.xlsx sheets ZnBr2_IN_OM01 and ZnBr2_OUT_OM01 (read only).
Times are the sampling start as recorded in the workbook (local time, CEST per
the paper's readSIPdata.m correction of GMT). Units follow the workbook headers.
"""
import json
from pathlib import Path
import pandas as pd

BASE = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication")
OUT = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard/ZnBr2_OM01")
RENAME = {"Sample Name": "sample_name", "Sampling Start": "timestamp", "Sampling Stop": "sampling_stop",
          "Q": "flow_mL_h", "EC": "EC_uS_cm", "pH": "pH", "F": "F_mmol_L", "Cl": "Cl_mmol_L",
          "Br": "Br_mmol_L", "NO3": "NO3_mmol_L", "PO4": "PO4_mmol_L", "SO4": "SO4_mmol_L",
          "Ca": "Ca_mmol_L", "Mg": "Mg_mmol_L", "Zn": "Zn_mmol_L", "K": "K_mmol_L", "Na": "Na_mmol_L",
          "Ca_MPAES": "Ca_MPAES_mmol_L", "Mg_MPAES": "Mg_MPAES_mmol_L", "Na_MPAES": "Na_MPAES_mmol_L"}
UNITS = {"flow_mL_h": "mL/h", "EC_uS_cm": "µS/cm", "F_mmol_L": "mmol/L", "Cl_mmol_L": "mmol/L",
         "Br_mmol_L": "mmol/L", "NO3_mmol_L": "mmol/L", "PO4_mmol_L": "mmol/L", "SO4_mmol_L": "mmol/L",
         "Ca_mmol_L": "mmol/L", "Mg_mmol_L": "mmol/L", "Zn_mmol_L": "mmol/L", "K_mmol_L": "mmol/L",
         "Na_mmol_L": "mmol/L", "Ca_MPAES_mmol_L": "mmol/L", "Mg_MPAES_mmol_L": "mmol/L",
         "Na_MPAES_mmol_L": "mmol/L"}

def write(side: str, sheet: str, stem: str, rep: int):
    df = pd.read_excel(BASE / "Geochem_data.xlsx", sheet_name=sheet, header=2)
    df = df.iloc[1:].dropna(how="all")  # row 3 holds the units
    df = df[df["Sample Name"].notna()]
    keep = [c for c in df.columns if c in RENAME]
    df = df[keep].rename(columns=RENAME)
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    df["sampling_stop"] = pd.to_datetime(df["sampling_stop"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    df.insert(1, "side", side)
    out = OUT / f"{stem}.csv"
    df.to_csv(out, index=False)
    units = {c: UNITS[c] for c in df.columns if c in UNITS}
    meta = {"measured_at": df["timestamp"].iloc[0], "instrument": "", "column_id": "OM01",
            "condition": f"ZnBr2-{side}", "replicate": rep, "series": f"OM01_ZnBr2-{side}",
            "kind": "monitoring", "time_column": "timestamp", "units": units,
            "user_comment": f"ZnBr2 {side} sheet of Geochem_data.xlsx ({sheet}); timestamps as recorded (CEST)"}
    (OUT / f"{stem}.csv.meta.json").write_text(json.dumps(meta, indent=2))
    return len(df)

if __name__ == "__main__":
    n_out = write("outflow", "ZnBr2_OUT_OM01", "20230508_OM01_ZnBr2-outflow", 1)
    n_in = write("inflow", "ZnBr2_IN_OM01", "20230508_OM01_ZnBr2-inflow", 1)
    print("outflow rows", n_out, "inflow rows", n_in)
