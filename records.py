"""
records.py - load Alice's Person Objects (PO_j, Eq. 47) from the generator's CSVs.

Every structure receives the same, already classified Person Objects:
  key   K_j  (Eq. 48)  the generator's sortable composite key string
  data  D_j  (Eq. 50)  the deterministic serialisation (bytes) that every structure hashes
  h_j = SHA-256(D_j)   (Eq. 51) is checked against the CSV column leaf_hash_sha256 on load

Risk computation is NOT done here; it is timed separately (risk.py timer, R1.12).
"""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import os as _os
import sys as _sys

# Windows consoles default to cp1252, which cannot print characters such as − → ± ρ µ.
for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# ------------------------------------------------------------------------------------
# Which dataset every script uses: "natural" (classes emerge from the model; main
# results) or "balanced" (25% per class; supplementary control).
# Change it here, or pass  --dataset natural  /  --dataset balanced  to any script.
# Results go to results/<dataset>/ so the two never mix.
# ------------------------------------------------------------------------------------
DATASET = _os.environ.get("ZTV_DATASET", "natural")
if "--dataset" in _sys.argv:
    _i = _sys.argv.index("--dataset")
    DATASET = _sys.argv[_i + 1]
    del _sys.argv[_i:_i + 2]
    _os.environ["ZTV_DATASET"] = DATASET
if DATASET not in ("balanced", "natural"):
    raise SystemExit(f"--dataset must be 'balanced' or 'natural', not {DATASET!r}")


def dataset_file(n: int, dataset: str | None = None) -> str:
    return f"alice_{dataset or DATASET}_D{n}.csv"


def results_dir(root: Path) -> Path:
    base = Path(_os.environ["ZTV_OUT"]) if _os.environ.get("ZTV_OUT") else root / "results"
    return base / DATASET


CLASSES = ("Low", "Medium", "High", "Critical")
CLASS_ORD = {c: i for i, c in enumerate(CLASSES)}
FLOAT_DP = 6

def data_dir(root: Path) -> Path:
    """Folder with the alice_<dataset>_D*.csv files: $ZTV_DATA, else root/data_pkg/output,
    root/output, root itself (all files in one folder), or ../data/output (repository layout)."""
    import os
    if os.environ.get("ZTV_DATA"):
        return Path(os.environ["ZTV_DATA"])
    for c in (root / "data_pkg" / "output", root / "output", root,
              root.parent / "data" / "output", root.parent / "data"):
        if (c / dataset_file(100)).exists():
            return c
    return root


def generator_path(root: Path) -> Path:
    """generate_alice.py: $ZTV_GEN, else root/data_pkg/, root/, or ../data/ (repository layout)."""
    import os
    if os.environ.get("ZTV_GEN"):
        return Path(os.environ["ZTV_GEN"])
    for c in (root / "data_pkg" / "generate_alice.py", root / "generate_alice.py",
              root.parent / "data" / "generate_alice.py"):
        if c.exists():
            return c
    return root / "generate_alice.py"


FLOAT_FIELDS = ("tuple_uniqueness_bits", "tuple_sensitivity_score", "ability_score",
                "benevolence_score", "integrity_score", "trust_score",
                "vulnerability_score", "sharing_risk_score")


@dataclass(frozen=True, slots=True)
class PO:
    sid: str
    key: str          # K_j, Eq. 48 (string sorts in the same order as the tuple)
    rc: int           # r(RC_j), 0..3
    data: bytes       # D_j, Eq. 50


def serialise(row: dict, dp: int = FLOAT_DP) -> bytes:
    """D_j (Eq. 50): JSON array of the Eq. 47 fields, fixed order, no whitespace,
    floats with exactly dp decimals, S_j as a JSON object with sorted keys.
    Byte-identical to generate_alice.serialise_po."""
    f = lambda x: format(float(x), f".{dp}f")
    fields = [
        row["sharing_id"], row["user_id"], row["organisation_id"],
        json.loads(row["shared_attribute_values_json"]),
        f(row["tuple_uniqueness_bits"]), f(row["tuple_sensitivity_score"]),
        f(row["ability_score"]), f(row["benevolence_score"]), f(row["integrity_score"]),
        f(row["trust_score"]), f(row["vulnerability_score"]), f(row["sharing_risk_score"]),
        row["risk_class"], row["timestamp_utc"],
    ]
    return json.dumps(fields, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def composite_key(row: dict, dp: int = FLOAT_DP) -> str:
    """K_j = (r(RC_j), SR_j, t_j, SID_j) (Eq. 48) as a sortable string."""
    sr = float(row["sharing_risk_score"])
    return f"{CLASS_ORD[row['risk_class']]}|{sr:0{dp + 4}.{dp}f}|{row['timestamp_utc']}|{row['sharing_id']}"


def row_to_po(row: dict) -> PO:
    return PO(sid=row["sharing_id"], key=composite_key(row),
              rc=CLASS_ORD[row["risk_class"]], data=serialise(row))


def load_rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_pos(path: Path, check: bool = True) -> list[PO]:
    """Load POs in arrival (timestamp) order and check Eq. 48 / Eq. 51 against the CSV."""
    rows = load_rows(path)
    pos = []
    for r in rows:
        po = row_to_po(r)
        if check:
            if po.key != r["composite_key"]:
                raise ValueError(f"{po.sid}: composite key differs from CSV")
            if hashlib.sha256(po.data).hexdigest() != r["leaf_hash_sha256"]:
                raise ValueError(f"{po.sid}: leaf hash differs from CSV (serialisation mismatch)")
        pos.append(po)
    return pos


def replacement_of(row: dict, suffix: str = "-R1") -> PO:
    """A superseding Person Object (correction / consent change, R1.6): same content,
    new sharing identifier, so a new key and new bytes. Replace = delete + insert."""
    r = dict(row)
    r["sharing_id"] = row["sharing_id"] + suffix
    return row_to_po(r)
