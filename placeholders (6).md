# Values for the response-letter placeholders (natural dataset)

All at n = 100,000 Person Objects (natural dataset) unless stated; mean ± SD over 10 runs; 95% CIs are in results/natural/bench_summary.csv. 'Overlap' = the 95% CIs of the two configurations overlap, so no difference should be claimed (R1.13).

| Placeholder | Comment | Value | Source / note |
|---|---|---|---|
| [X] | Summary, R1.18 | **28%** (ZTV) / 27% (ZTV no cache) more build cost than MB-tree | build 18.98 ± 2.06 vs 14.96 ± 2.27 µs/record; per-run paired SD 16 pts; CI overlap: False |
| [Y] | Summary, R1.18 | ZTV no cache: **-12%** (CI overlap: True); ZTV with cache, cold: +5% (overlap: True) | first authenticated read 16.38 ± 1.26 / 19.54 ± 3.16 vs MB-tree 19.95 ± 5.08 µs |
| [W] | R1.18 | **84%** faster | cached read 3.29 ± 0.59 µs vs MB-tree authenticated read 19.95 ± 5.08 µs (best case: no update since verification) |
| [r] | R1.6 | **37.6 µs** | replace 37.57 ± 5.42 µs |
| [d] | R1.6 | **24.1 µs** | delete 24.13 ± 4.25 µs |
| [P] | R1.7 | **5.5%** (−0.1) to **17.8%** (+0.1) | 100.0% / 100.0% of changes are to the neighbouring class; largest moves: +0.1: Critical→High 10.4%, Medium→Low 4.1%; −0.1: High→Critical 3.5%, Medium→High 1.0% |
| [Z0] | R1.9 | **17.9%** | ρ = 0; largest moves: Critical→High 16.9%, High→Medium 0.6% |
| [Z1] | R1.9 | **7.7%** | ρ = 1; largest moves: High→Critical 6.5%, Medium→High 0.8% |
| [C] | R1.12 | **2.20 µs** per PO | ± 0.19; reproduces every class in the CSV |
| [a] | R1.14 | **16.55%** | of the raw payload (ZTV) |
| [h] | R1.14 | **9.75%** | of the raw payload (ZTV) |
| [g] | R1.14 | **0.0003%** | of the raw payload (ZTV) |
| [s] | R1.14 | **-0.0003 percentage points** | ZTV 26.30% vs MB-tree 26.30%: ZTV adds 108 bytes (4 group entries, vault root, counter, tag) but its four smaller trees use slightly fewer index bytes than one MB-tree, so the net difference is effectively zero |
| [hmax] / [hmin] | R1.15 | **4 / 3** | group heights L/M/H/C = 3/4/4/4, sizes 7389/18457/48766/25388; MB-tree height 4 |
| [H] | R1.16 | **6.8%** | 10% replacements, vault-wide invalidation (letter's design); group scope: 14.0% |
| [L] | R1.16, R2.6 | **7.7% ± 20.8** (95% CI -7.2 to 22.6): **no measurable reduction** | see the replacement-rate table below; the letter's sentence must change |
| [S] | R2.6 | **26.3%** | storage overhead (byte model in README) |
| [M] | R2.6 | **10.6 MiB** | peak traced allocation while building, excluding the Person Objects themselves (deterministic, 1 measurement) |
| [I] | R2.6 | **19.0 µs** | insertion per record incl. path rehash and HMAC tag |
| [R] | R2.6 | **16.4 µs** | first authenticated read (cold cache: 19.5 µs) |
| [CPU] [RAM] [OS] [Python] | R2.7 | 12th Gen Intel(R) Core(TM) i7-1255U (12 logical CPUs); 15.7 GiB; Windows-11-10.0.26300-SP0; Python 3.13.0 (OpenSSL 3.0.15 3 Sep 2024) | machine that produced these results (from environment.json) |
| [b] | R2.7 | **32** | B+-tree order (max entries per node) |

## Best case of the cache (replaces the 87.19% claim)

| n | ZTV first read (µs) | ZTV cached read (µs) | reduction |
|---|---|---|---|
| 100 | 6.54 ± 0.53 | 1.35 ± 0.05 | 79.3% |
| 1,000 | 9.24 ± 2.08 | 1.76 ± 0.38 | 80.9% |
| 10,000 | 15.60 ± 5.53 | 2.68 ± 1.01 | 82.8% |
| 100,000 | 19.54 ± 3.16 | 3.29 ± 0.59 | 83.2% |

## Mixed workload at n = 100,000: effect of the replacement rate (Zipf reads, s = 1)

| replacements | config | hit rate | read µs | reduction vs cache off (95% CI) |
|---|---|---|---|---|
| 0% | cache off | 0.0% | 18.60 ± 4.58 | 0.0% (0.0 to 0.0) |
| 0% | cache on (vault scope) | 62.6% | 11.89 ± 3.28 | 33.9% (17.1 to 50.8) |
| 0% | cache on (group scope) | 62.6% | 11.44 ± 2.16 | 35.6% (21.5 to 49.8) |
| 1% | cache off | 0.0% | 17.82 ± 1.86 | 0.0% (0.0 to 0.0) |
| 1% | cache on (vault scope) | 22.5% | 14.89 ± 2.39 | 15.7% (4.3 to 27.1) |
| 1% | cache on (group scope) | 31.9% | 11.78 ± 0.89 | 33.2% (27.1 to 39.4) |
| 10% | cache off | 0.0% | 17.61 ± 2.36 | 0.0% (0.0 to 0.0) |
| 10% | cache on (vault scope) | 6.8% | 15.93 ± 1.94 | 7.7% (-7.2 to 22.6) |
| 10% | cache on (group scope) | 14.0% | 17.06 ± 4.41 | -0.7% (-31.0 to 29.7) |

## Full results (mean ± SD, 10 runs)

| n | structure | build µs/rec | read µs | cached µs | delete µs | replace µs | open ms | peak MiB | storage % | height |
|---|---|---|---|---|---|---|---|---|---|---|
| 100 | B+ tree | 0.55 ± 0.03 | 0.40 ± 0.08 | – | 0.60 ± 0.17 | 0.99 ± 0.25 | – | 0.00 | 15.62 | 2 |
| 100 | Merkle tree | 5.09 ± 1.53 | 8.24 ± 1.84 | – | 8.88 ± 2.93 | 15.42 ± 3.51 | – | 0.02 | 35.32 | 8 |
| 100 | MB-tree | 4.94 ± 0.20 | 4.93 ± 0.13 | – | 4.32 ± 0.14 | 9.24 ± 0.79 | – | 0.02 | 24.99 | 2 |
| 100 | ZTV (no cache) | 7.93 ± 1.46 | 5.46 ± 0.64 | – | 7.41 ± 0.40 | 14.91 ± 0.56 | 0.36 ± 0.04 | 0.02 | 25.10 | 1/1/2/1 |
| 100 | ZTV | 7.57 ± 0.72 | 6.54 ± 0.53 | 1.35 ± 0.05 | 7.55 ± 0.39 | 15.12 ± 1.16 | 0.36 ± 0.05 | 0.02 | 25.10 | 1/1/2/1 |
| 1,000 | B+ tree | 0.72 ± 0.22 | 0.57 ± 0.16 | – | 0.84 ± 0.23 | 1.62 ± 0.54 | – | 0.03 | 16.28 | 3 |
| 1,000 | Merkle tree | 8.65 ± 2.85 | 14.16 ± 6.37 | – | 14.98 ± 4.78 | 26.79 ± 5.93 | – | 0.20 | 36.02 | 11 |
| 1,000 | MB-tree | 7.68 ± 1.70 | 8.76 ± 2.20 | – | 8.32 ± 1.62 | 17.13 ± 3.97 | – | 0.11 | 25.89 | 3 |
| 1,000 | ZTV (no cache) | 11.42 ± 3.39 | 8.16 ± 1.99 | – | 11.23 ± 3.04 | 23.38 ± 5.84 | 3.44 ± 0.73 | 0.11 | 25.89 | 2/2/2/2 |
| 1,000 | ZTV | 11.19 ± 3.13 | 9.24 ± 2.08 | 1.76 ± 0.38 | 11.76 ± 3.51 | 22.21 ± 4.79 | 3.94 ± 1.45 | 0.11 | 25.89 | 2/2/2/2 |
| 10,000 | B+ tree | 0.83 ± 0.14 | 0.74 ± 0.10 | – | 1.17 ± 0.14 | 1.68 ± 0.26 | – | 0.32 | 16.42 | 3 |
| 10,000 | Merkle tree | 11.34 ± 3.18 | 16.21 ± 1.80 | – | 17.33 ± 3.17 | 31.24 ± 8.47 | – | 1.94 | 36.05 | 15 |
| 10,000 | MB-tree | 10.69 ± 2.47 | 11.07 ± 2.71 | – | 12.07 ± 3.48 | 22.26 ± 7.15 | – | 1.06 | 26.10 | 3 |
| 10,000 | ZTV (no cache) | 15.48 ± 1.99 | 12.10 ± 3.36 | – | 15.78 ± 3.58 | 30.23 ± 4.93 | 34.64 ± 5.66 | 1.06 | 26.09 | 3/3/3/3 |
| 10,000 | ZTV | 15.92 ± 3.72 | 15.60 ± 5.53 | 2.68 ± 1.01 | 19.81 ± 5.69 | 41.12 ± 21.18 | 37.06 ± 8.56 | 1.06 | 26.09 | 3/3/3/3 |
| 100,000 | B+ tree | 1.03 ± 0.17 | 1.81 ± 0.58 | – | 3.03 ± 0.78 | 2.30 ± 0.33 | – | 3.24 | 16.55 | 4 |
| 100,000 | Merkle tree | 14.37 ± 1.05 | 24.55 ± 7.81 | – | 26.65 ± 11.28 | 37.14 ± 12.68 | – | 21.09 | 36.13 | 18 |
| 100,000 | MB-tree | 14.96 ± 2.27 | 19.95 ± 5.08 | – | 20.89 ± 3.98 | 31.09 ± 4.76 | – | 10.62 | 26.30 | 4 |
| 100,000 | ZTV (no cache) | 18.64 ± 1.68 | 16.38 ± 1.26 | – | 23.99 ± 3.42 | 37.54 ± 5.13 | 364.54 ± 50.65 | 10.62 | 26.30 | 3/4/4/4 |
| 100,000 | ZTV | 18.98 ± 2.06 | 19.54 ± 3.16 | 3.29 ± 0.59 | 24.13 ± 4.25 | 37.57 ± 5.42 | 368.14 ± 57.80 | 10.62 | 26.30 | 3/4/4/4 |
