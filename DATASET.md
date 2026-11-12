# Alice synthetic sharing-event datasets for the Z-Trust Vault (ZTV)

`generate_alice.py` produces the Person Object (PO) datasets used to evaluate ZTV.
`validate_alice.py` recomputes every equation from the CSV files alone and checks them.
Running the generator again with the same seed gives byte-identical files.

```
python generate_alice.py              # writes ./output/  (about 25 s)
python validate_alice.py output       # prints "ALL CHECKS PASSED"
```

Requirements: Python 3.9+ and numpy.

## What changed from the original datasets, and why

| # | Original dataset | Corrected generator | Reviewer comment |
|---|---|---|---|
| C1 | Random noise added to TU. The same attributes with the same values gave 5.26–6.69 bits. | U is computed deterministically by Eq. 12. TU depends only on which attributes are shared. | R1.11, R1.24 |
| C2 | TS = TU / TU_max (Eqs. 15–16), where N_z meant a population size for some attributes and a number of categories for others | TS = min(1, TU / log₂ N_pop), with N_pop = 1.4 × 10⁹ (India) and log₂ N_pop = 30.38 bits. Eq. 16 is removed. | R1.7, R1.11 (Fix 3) |
| C3 | Risk class fixed in advance in a strict Low→Medium→High→Critical rotation | The class is an output of Eq. 45 and is never an input | R1.7, R2.2 |
| C4 | Organisation and template chosen to hit the target class (bank KYC went to unverified apps 2,599 times and to banks 0 times) | The organisation is drawn first (Zipf, s = 1), then a template from that organisation type's request profile | R2.1 |
| C5 | Only an exactly balanced dataset | **natural** dataset (classes emerge) plus **balanced** dataset (class-stratified sample of the same process) | R1.15, R2.1 |
| C6 | Leaf hash serialisation undocumented | A documented canonical serialisation (below) | R2.10, Eqs. 50–51 |
| C7 | Timestamps ran to 2031 | Poisson arrivals (mean gap 55 min) from 2015-01-01; the last event is in 2025 | R1.11 |
| C8 | Sec. 5 said "100 POs to 100 organisations" | 120 organisations in 8 types; organisations receive repeated sharings | R1.11 |

## Model and parameters

All parameters are in `CONFIG` at the top of the generator.

| Quantity | Equation | Value used |
|---|---|---|
| Attribute uniqueness U | Eq. 12 | −log₂ p, with p per attribute in `attributes.csv` |
| Tuple uniqueness TU | Eq. 14 | Σ U over the shared attributes |
| Tuple sensitivity TS | Fix 3, replaces Eqs. 15–16 | min(1, TU / log₂ N_pop), N_pop = 1.4 × 10⁹ |
| ABI normalisation | Eq. 21 | (x − 1) / 6 |
| Weights | Eqs. 22–24 | w_A = w_B = w_I = 1/3 |
| Trust | Eqs. 30–32 | weakness-adjusted T_WA, **ρ = 0.5** |
| Time-updated trust | Eq. 33 | **not used**; static ABI (move to future work) |
| Vulnerability | Eq. 34 | V = 1 − T |
| Sharing risk | Eq. 37/39 | SR = TS (1 + λV), **λ = 1** |
| Risk class | Eq. 45 | Low < 0.5 ≤ Medium < 1.0 ≤ High < 1.5 ≤ Critical |
| Composite key | Eq. 48 | `r(RC)|SR (10.6f)|t|SID` |

### Sharing events
- **Organisation:** one of 120, drawn with Zipf weights (s = 1.0) over a random ranking. The most frequent organisation receives about 19% of sharings and the least frequent at least 133 of the 100,000.
- **Template:** drawn from the organisation type's request profile (`templates.json`).
- **Attributes:** the template's core attributes are always shared. With probability 0.5 no optional attribute is added; otherwise 1…max_extra optional attributes are drawn uniformly from the attributes not in the core. This models over-collection.
- **Alice's values:** fixed, one value per attribute.

### Organisations
| Type | Count |
|---|---|
| Hospital | 19 |
| Highly Trusted Institution | 18 |
| Regulated Bank | 16 |
| Government Service | 15 |
| E-commerce Platform | 14 |
| Local Service Provider | 14 |
| Social Platform | 13 |
| Unverified Application | 11 |

A, B and I are each drawn from a normal distribution with a type-specific mean and SD, truncated to [1, 7] and rounded to 2 decimals. The parameters were fitted to the 120 organisations in the original data. Every organisation's values are listed in `organisations.csv`.

### Balanced dataset
Events from the same natural process are collected per class until each class has n/4. They are then interleaved in permuted blocks of four, so every prefix of length 4k is exactly balanced. This over-samples the rare Low class, so use this dataset for structural benchmarks only, and say so in the paper.

### Nesting
D100 is the first 100 rows of D1000, D1000 the first 1,000 rows of D10000, and so on. SIDs: `N000001…` (natural) and `B000001…` (balanced).

## Leaf-hash serialisation (Eq. 50)

D_j is a JSON array of the Eq. 47 fields, in this order:

```
[SID, UID, O_k, S_j, TU, TS, A, B, I, T, V, SR, RC, t]
```

- S_j is a JSON object of attribute → value, with keys sorted.
- Numbers are written as strings with exactly 6 decimals.
- Encoding is UTF-8, with no whitespace (`separators=(",", ":")`).
- H_j = SHA-256(D_j) (Eq. 51).

Use the same function (`serialise_po`) in the B+ tree, Merkle tree and ZTV code, so that all three structures hash identical bytes.

## CSV columns
`sharing_id, user_id, user_name, organisation_id, organisation_name, organisation_category, tuple_template, attribute_count, shared_attribute_names, shared_attribute_values_json, tuple_uniqueness_bits, identification_bits, tuple_sensitivity_score, ability_score, benevolence_score, integrity_score, trust_score, vulnerability_score, sharing_risk_score, risk_class, timestamp_utc, composite_key, leaf_hash_sha256`

Changes from the old files:
- `tuple_maximum_bits` is replaced by `identification_bits`, which is log₂ N_pop.
- `*_likert` is renamed `*_score`, because the values are continuous scores on the 1–7 scale.

## Dataset statistics (seed 2026)

| Dataset | Orgs | POs/org (median / max) | Low % | Medium % | High % | Critical % | Attributes per PO (mean ± SD) | TS = 1 % | Serialised PO (bytes) |
|---|---|---|---|---|---|---|---|---|---|
| natural D100 | 41 | 2 / 14 | 9.0 | 12.0 | 50.0 | 29.0 | 7.36 ± 2.61 | 73.0 | 359 |
| natural D1000 | 114 | 3 / 191 | 7.5 | 18.1 | 49.1 | 25.3 | 7.11 ± 2.21 | 72.3 | 350 |
| natural D10000 | 120 | 30.5 / 1,902 | 7.4 | 18.2 | 48.9 | 25.5 | 7.11 ± 2.16 | 72.5 | 350 |
| natural D100000 | 120 | 302 / 18,832 | 7.4 | 18.5 | 48.8 | 25.4 | 7.09 ± 2.17 | 72.2 | 349 |
| balanced D100 | 44 | 1 / 12 | 25 | 25 | 25 | 25 | 5.95 ± 2.22 | 50.0 | 311 |
| balanced D1000 | 110 | 3.5 / 154 | 25 | 25 | 25 | 25 | 6.15 ± 2.42 | 48.9 | 317 |
| balanced D10000 | 120 | 32.5 / 1,528 | 25 | 25 | 25 | 25 | 6.11 ± 2.39 | 48.8 | 315 |
| balanced D100000 | 120 | 313 / 15,120 | 25 | 25 | 25 | 25 | 6.12 ± 2.41 | 48.9 | 316 |

The full table is in `output/dataset_statistics.csv`.

## Attribute reference table (feeds Eq. 12)

`attributes.csv` lists each attribute's category (Table 1), Alice's value, p, U and the basis for p.
- **Unique identifiers** (username, email, driving licence, mobile, government ID, bank account): f = 1 in N_z = N_pop, giving 30.38 bits each.
- **Full name:** from the EFNU lookup (Name Dataset, India), giving 21.53 bits.
- **Date of birth:** uniform over 100 years, giving 15.16 bits.
- **The other 16 attributes** carry over the probabilities used in the original datasets.

**Before submission, every row marked "carried over" or "cite source" needs a cited reference population**, or must be stated explicitly as an assumed synthetic distribution (R1.11). The request profiles in `ORG_TYPES` are the authors' design assumptions. State them as such, or ground them in a data-practice corpus such as OPP-115.

## Notes for the paper
- Local Service Providers come out 100% Critical: low trust (mean T = 0.33) combined with identifying templates (TS = 1) gives SR ≥ 1.55. Low-class events come almost only from the minimal-preferences and anonymous-survey templates. This is the model behaving as specified, and is worth one sentence in the results.
- The Zipf exponent, the share of POs with no optional attribute, and the request profiles change the class mix. If a reviewer asks, report them as generator parameters and show one sensitivity run.
