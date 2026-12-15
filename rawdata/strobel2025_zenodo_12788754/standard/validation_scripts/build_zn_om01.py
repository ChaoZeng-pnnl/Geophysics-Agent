"""Build the standard-format ZnBr2 OM01 run set from the Strobel et al. (2025) archive.

Raw inputs are read only. Outputs go to a new folder under rawdata/.
One SIP run per electrode pair (top, mid, bot). Each pair file is derived from the
raw channel-3 export by keeping only that pair's columns; the header and every
other field are copied unchanged. Geometric factors come from GeomFactors.xlsx
(column 7, metres converted to cm).
"""
import csv, hashlib, json, re, sys
from pathlib import Path
from datetime import datetime
import pandas as pd

BASE = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication")
OUT = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard/ZnBr2_OM01")
COLUMN = "OM01"
CONDITION = "ZnBr2"
# Response channel per electrode pair, from the raw export: Chan-7 top, Chan-8 mid, Chan-9 bot.
PAIRS = {"top": 7, "mid": 8, "bot": 9}
# Column index (0-based) of each pair's Magnitude, Phase, Impedance within the data rows.
PAIR_COLS = {7: (3, 4, 5), 8: (6, 7, 8), 9: (9, 10, 11)}
COMMON_COLS = (0, 1, 2, 12, 13, 14)  # X_Value, AO rate, Frequency, TimeStamp, Loop, Seq.Loop

def sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def geom_cm():
    g = pd.read_excel(BASE / "SIP_data/GeomFactors.xlsx", header=None)
    row = g[g[1] == 7].iloc[0]  # column 7 in the 'Säulennummer' column
    assert int(row[1]) == 7, row
    return {"top": round(float(row[12]) * 100, 4), "mid": round(float(row[13]) * 100, 4),
            "bot": round(float(row[14]) * 100, 4)}

def derive_pair(src: Path, dst: Path, pair: str, ch: int, when: datetime):
    lines = src.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    header_end = next(i for i, l in enumerate(lines) if l.startswith("X_Value"))
    out = []
    date_s, time_s = when.strftime("%d/%m/%Y"), when.strftime("%H:%M:%S")
    for i, line in enumerate(lines):
        # The instrument clock was not set (every header reads 2012). Replace the
        # header date and time with the GMT stamp from the filename; the original
        # values are kept in manifest_sip.csv.
        if line.startswith("Date,"):
            out.append(f"Date,{date_s},\n")
            continue
        if line.startswith("Time,"):
            out.append(f"Time,{time_s},\n")
            continue
        if line.startswith("Response Channel Nums"):
            out.append(f"Response Channel Nums,{ch},\n")
            continue
        if i == header_end:
            out.append(",".join(["X_Value", "AO_sampling_rate", "Frequency[Hz]",
                                 "Magnitude[ratio]", "Phase_Shift[rad]", "Impedance[Ohms]",
                                 "TimeStamp[Sec]", "Loop", "Seq. Loop", ""]) + "\n")
            continue
        if i < header_end and line.startswith(",,,Chan-"):
            out.append(",,," + f"Chan-{ch},Chan-{ch},Chan-{ch}," + ",,,,,,\n")
            continue
        if i <= header_end or not line.strip():
            out.append(line)
            continue
        fields = next(csv.reader([line]))
        m, p, z = PAIR_COLS[ch]
        keep = [fields[0], fields[1], fields[2], fields[m], fields[p], fields[z],
                fields[12], fields[13], fields[14]]
        out.append(",".join(keep) + "\n")
    dst.write_text("".join(out), encoding="utf-8")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    k = geom_cm()
    raw_dir = BASE / "SIP_data/ZnBr2"
    files = sorted(p for p in raw_dir.glob("*ch3*.csv"))
    assert len(files) == 215, len(files)  # two .log files also match ch3 and are excluded
    manifest = []
    rep_counter = {}
    for src in files:
        stamp = src.name.split("-")[0]  # e.g. 20230507T1900Z
        when = datetime.strptime(stamp, "%Y%m%dT%H%MZ")
        day = when.strftime("%Y%m%d")
        for pair, ch in PAIRS.items():
            key = (day, pair)
            rep_counter[key] = rep_counter.get(key, 0) + 1
            rep = rep_counter[key]
            stem = f"{day}_{COLUMN}_{CONDITION}-{pair}_{rep}"
            dst = OUT / f"{stem}.csv"
            orig = next(l for l in src.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("Date,"))
            derive_pair(src, dst, pair, ch, when)
            side = {"measured_at": when.isoformat(), "instrument": "O&E PSIP",
                    "column_id": COLUMN, "condition": f"{CONDITION}-{pair}",
                    "replicate": rep, "series": f"{COLUMN}_{CONDITION}-{pair}",
                    "geometric_factor_cm": k[pair], "kind": "sip_sweep",
                    "user_comment": f"Electrode pair {pair} (channel {ch}); derived from {src.name}; "
                                    "times as recorded in the raw export (GMT)"}
            (OUT / f"{stem}.csv.meta.json").write_text(json.dumps(side, indent=2))
            manifest.append({"standard_file": dst.name, "raw_file": src.name, "raw_header_date": orig,
                             "raw_sha256": sha256(src), "pair": pair, "channel": ch})
    pd.DataFrame(manifest).to_csv(OUT / "manifest_sip.csv", index=False)
    print("SIP runs written:", len(manifest), "geometric factors (cm):", k)

if __name__ == "__main__":
    main()
