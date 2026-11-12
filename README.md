# Z-Trust Vault: An On-Device, Risk-Aware and Tamper-Evident Record of Personal Data Sharing Events

Code and data for the revised manuscript ARRAY-D-26-06532. Python 3.10+ and numpy
(`pip install -r requirements.txt`).

## Run everything

```
python run_all.py            # complete study, both datasets (~30 min)
python run_all.py --quick    # 2-minute smoke test of the setup
```

Results: `results/natural/placeholders.md` (main results) and
`results/balanced/placeholders.md` (supplementary control), plus the raw CSVs next to them.

## Files, in order of execution

| # | File | What it does |
|---|---|---|
| 1 | `generate_alice.py` | Generates Alice's sharing events (seed 2026) into `output/`: natural and balanced datasets of 10², 10³, 10⁴ and 10⁵ Person Objects, plus `organisations.csv`, `attributes.csv`, `templates.json`, `dataset_statistics.csv` |
| 2 | `validate_alice.py` | Recomputes every derived value (Eqs. 10–30 of the paper) from the CSVs alone and checks them |
| – | `records.py` | Library: loads Person Objects; serialisation D_j (Eq. 29) and key K_j (Eq. 27), checked against each row's `leaf_hash_sha256` and `composite_key`; dataset switch |
| – | `structures.py` | Library: B⁺ tree, Merkle tree, MB-tree, Z-Trust Vault (four risk groups, keyed rollback-protected root, verified-object cache) |
| 3 | `test_structures.py` | Correctness tests and attack tests (modification, deletion, forged root, rollback, regrouping, wrong key, stale cache, key relabelling) |
| 4 | `risk.py sensitivity` | Class changes when thresholds shift by ±0.1 and for ρ = 0 and ρ = 1 |
| 5 | `risk.py timer` | Risk-computation time per Person Object |
| 6 | `bench.py` | 5 structures × 4 sizes × 10 runs: build, read, cached read, delete, replace, open, memory, storage, height |
| 6b | `keycheck.py` | Cost of the key-binding check per read (reported separately in Sec. 8.3) |
| 7 | `mixed.py` | Mixed workload at 10⁵: Zipf reads with replacements, cache on and off |
| 8 | `placeholders.py` | Summarises all results in `results/<dataset>/placeholders.md` |
| 9 | `figures.py` | Result figures with 95% CI error bars in `figures/<dataset>/` (vector PDF and PNG); fig1–fig7 here are Figs. 2–8 of the paper |
| – | `run_all.py` | Runs steps 1–9 for both datasets |

Steps 3–9 use the **natural** dataset unless `--dataset balanced` is added.
`DATASET.md` describes the data model and parameters.

## Datasets
- **natural**: risk classes follow from the model (7.4% Low, 18.5% Medium, 48.8% High, 25.4%
  Critical). All main results.
- **balanced**: a class-stratified sample of the same process, 25% per class. Over-samples
  the rare Low class, so it is used only as a structural control, not for risk-model results.

`generate_alice.py` is deterministic: the same seed gives byte-identical files. The two
10⁵-event CSVs (53–58 MB) are excluded from git (see `.gitignore`) and are recreated by step 1.

## Implementation notes
- **Hashes** live inside the B⁺-tree nodes (MB-tree style). An update rehashes only the touched
  nodes and their ancestors; an authenticated read recomputes the path to the group root, then
  the vault root R = H(0x02 ‖ four group digests).
- **Deletion** removes the leaf entry (no tombstone) with borrow/merge on underflow. The Merkle
  baseline deletes with a tombstone.
- **Keyed root**: τ = HMAC-SHA256(K, R ‖ counter); the counter advances on every insertion or
  deletion. Opening a vault recomputes R from storage and checks τ and the counter (rollback).
  Key and counter are held by a simulated keystore object, never written to storage.
- **Cache**: process memory only, empty after opening; an entry holds h_j and the root version and
  is used only while that version is current. A hit still rehashes the stored record.
- **Key binding**: search keys are not hashed, so an authenticated read checks that the
  record's serialisation begins with the requested SID (`structures.bound_to_key`). This check
  was added after the reported benchmarks were run; `keycheck.py` measures its cost.
- **Timing**: `time.perf_counter_ns`, garbage collection disabled in timed sections, a fresh
  structure per run, the same targets for every structure, risk computation excluded.
- **Storage model**: keys at their UTF-8 length, 8-byte pointers, 32-byte hashes; ZTV adds
  108 bytes (4 group entries, vault root, counter, tag).

## Results reported in the paper
`paper_results/` holds the exact outputs behind the manuscript's tables and figures, measured on
the authors' laptop (Intel Core i7-1255U, Windows 11, Python 3.13.0; see
`paper_results/natural/environment.json`): raw and summary CSVs, `placeholders.md` and the
figures, for the natural (main) and balanced (control) datasets. Re-running `run_all.py` writes
fresh results to `results/` without touching them; timings will differ by machine, while the
deterministic results (storage, heights, group sizes, class changes) are identical.

## Data
Datasets: Mendeley Data, version 2 (DOI to be added). Version 1 (doi:10.17632/x5ctb3tv3r.1)
holds the datasets of the original submission.
