# Values for the response-letter placeholders (balanced dataset)

All at n = 100,000 Person Objects (balanced dataset) unless stated; mean ± SD over 10 runs; 95% CIs are in results/balanced/bench_summary.csv. 'Overlap' = the 95% CIs of the two configurations overlap, so no difference should be claimed (R1.13).

| Placeholder | Comment | Value | Source / note |
|---|---|---|---|
| [X] | Summary, R1.18 | **32%** (ZTV) / 29% (ZTV no cache) more build cost than MB-tree | build 24.95 ± 2.21 vs 18.97 ± 1.22 µs/record; per-run paired SD 8 pts; CI overlap: False |
| [Y] | Summary, R1.18 | ZTV no cache: **+14%** (CI overlap: True); ZTV with cache, cold: +32% (overlap: True) | first authenticated read 25.31 ± 5.58 / 28.40 ± 7.94 vs MB-tree 22.76 ± 4.56 µs |
| [W] | R1.18 | **78%** faster | cached read 4.98 ± 1.42 µs vs MB-tree authenticated read 22.76 ± 4.56 µs (best case: no update since verification) |
| [r] | R1.6 | **53.9 µs** | replace 53.93 ± 13.43 µs |
| [d] | R1.6 | **32.0 µs** | delete 32.00 ± 3.17 µs |
| [P] | R1.7 | **6.2%** (−0.1) to **17.6%** (+0.1) | 100.0% / 100.0% of changes are to the neighbouring class; largest moves: +0.1: Critical→High 10.2%, Medium→Low 5.7%; −0.1: Low→Medium 3.2%, High→Critical 1.7% |
| [Z0] | R1.9 | **17.6%** | ρ = 0; largest moves: Critical→High 16.6%, Medium→Low 0.6% |
| [Z1] | R1.9 | **5.7%** | ρ = 1; largest moves: High→Critical 3.2%, Low→Medium 1.5% |
| [C] | R1.12 | **2.35 µs** per PO | ± 0.29; reproduces every class in the CSV |
| [a] | R1.14 | **18.26%** | of the raw payload (ZTV) |
| [h] | R1.14 | **10.76%** | of the raw payload (ZTV) |
| [g] | R1.14 | **0.0003%** | of the raw payload (ZTV) |
| [s] | R1.14 | **-0.0042 percentage points** | ZTV 29.02% vs MB-tree 29.02%: ZTV adds 108 bytes (4 group entries, vault root, counter, tag) but its four smaller trees use slightly fewer index bytes than one MB-tree, so the net difference is effectively zero |
| [hmax] / [hmin] | R1.15 | **4 / 4** | group heights L/M/H/C = 4/4/4/4, sizes 25000/25000/25000/25000; MB-tree height 4 |
| [H] | R1.16 | **6.8%** | 10% replacements, vault-wide invalidation (letter's design); group scope: 15.2% |
| [L] | R1.16, R2.6 | **-8.8% ± 11.3** (95% CI -16.8 to -0.7): **no measurable reduction** | see the replacement-rate table below; the letter's sentence must change |
| [S] | R2.6 | **29.0%** | storage overhead (byte model in README) |
| [M] | R2.6 | **10.6 MiB** | peak traced allocation while building, excluding the Person Objects themselves (deterministic, 1 measurement) |
| [I] | R2.6 | **25.0 µs** | insertion per record incl. path rehash and HMAC tag |
| [R] | R2.6 | **25.3 µs** | first authenticated read (cold cache: 28.4 µs) |
| [CPU] [RAM] [OS] [Python] | R2.7 | 12th Gen Intel(R) Core(TM) i7-1255U (12 logical CPUs); 15.7 GiB; Windows-11-10.0.26300-SP0; Python 3.13.0 (OpenSSL 3.0.15 3 Sep 2024) | authors' laptop |
| [b] | R2.7 | **32** | B+-tree order (max entries per node) |

## Best case of the cache (replaces the 87.19% claim)

| n | ZTV first read (µs) | ZTV cached read (µs) | reduction |
|---|---|---|---|
| 100 | 10.22 ± 4.40 | 2.39 ± 1.14 | 76.7% |
| 1,000 | 8.62 ± 1.26 | 1.73 ± 0.19 | 79.9% |
| 10,000 | 13.19 ± 2.62 | 2.05 ± 0.24 | 84.5% |
| 100,000 | 28.40 ± 7.94 | 4.98 ± 1.42 | 82.5% |

## Mixed workload at n = 100,000: effect of the replacement rate (Zipf reads, s = 1)

| replacements | config | hit rate | read µs | reduction vs cache off (95% CI) |
|---|---|---|---|---|
| 10% | cache off | 0.0% | 20.47 ± 1.56 | 0.0% (0.0 to 0.0) |
| 10% | cache on (vault scope) | 6.8% | 22.14 ± 1.45 | -8.8% (-16.8 to -0.7) |
| 10% | cache on (group scope) | 15.2% | 19.97 ± 1.26 | 2.2% (-2.8 to 7.2) |

## Full results (mean ± SD, 10 runs)

| n | structure | build µs/rec | read µs | cached µs | delete µs | replace µs | open ms | peak MiB | storage % | height |
|---|---|---|---|---|---|---|---|---|---|---|
| 100 | B+ tree | 0.79 ± 0.03 | 0.58 ± 0.13 | – | 0.89 ± 0.25 | 1.43 ± 0.28 | – | 0.00 | 18.01 | 2 |
| 100 | Merkle tree | 7.75 ± 2.24 | 11.95 ± 3.20 | – | 11.48 ± 3.07 | 21.56 ± 5.77 | – | 0.02 | 40.71 | 8 |
| 100 | MB-tree | 7.96 ± 1.93 | 8.12 ± 1.91 | – | 6.97 ± 1.46 | 14.59 ± 2.96 | – | 0.02 | 28.81 | 2 |
| 100 | ZTV (no cache) | 15.00 ± 8.09 | 8.31 ± 2.74 | – | 12.37 ± 7.12 | 25.69 ± 13.75 | 0.59 ± 0.21 | 0.02 | 28.51 | 1/1/1/1 |
| 100 | ZTV | 11.06 ± 3.02 | 10.22 ± 4.40 | 2.39 ± 1.14 | 10.95 ± 2.56 | 21.56 ± 5.23 | 0.50 ± 0.03 | 0.02 | 28.51 | 1/1/1/1 |
| 1,000 | B+ tree | 0.71 ± 0.15 | 0.51 ± 0.04 | – | 0.73 ± 0.07 | 1.34 ± 0.12 | – | 0.03 | 17.99 | 3 |
| 1,000 | Merkle tree | 7.75 ± 1.19 | 11.53 ± 1.00 | – | 12.05 ± 1.25 | 22.63 ± 2.25 | – | 0.20 | 39.82 | 11 |
| 1,000 | MB-tree | 7.76 ± 1.10 | 7.99 ± 0.73 | – | 7.63 ± 0.77 | 17.11 ± 2.95 | – | 0.11 | 28.62 | 3 |
| 1,000 | ZTV (no cache) | 11.14 ± 2.00 | 8.69 ± 4.10 | – | 10.53 ± 1.46 | 26.62 ± 13.79 | 4.48 ± 1.97 | 0.11 | 28.64 | 2/2/2/2 |
| 1,000 | ZTV | 10.95 ± 2.71 | 8.62 ± 1.26 | 1.73 ± 0.19 | 11.24 ± 2.08 | 21.55 ± 3.23 | 3.32 ± 0.30 | 0.11 | 28.64 | 2/2/2/2 |
| 10,000 | B+ tree | 0.84 ± 0.08 | 0.76 ± 0.11 | – | 1.18 ± 0.15 | 1.71 ± 0.23 | – | 0.31 | 18.15 | 3 |
| 10,000 | Merkle tree | 10.89 ± 1.73 | 18.02 ± 3.25 | – | 17.67 ± 2.75 | 29.65 ± 2.55 | – | 1.94 | 39.97 | 15 |
| 10,000 | MB-tree | 10.62 ± 1.35 | 11.96 ± 3.23 | – | 11.03 ± 1.55 | 20.69 ± 3.63 | – | 1.05 | 28.85 | 3 |
| 10,000 | ZTV (no cache) | 15.77 ± 2.98 | 11.25 ± 2.00 | – | 14.90 ± 1.81 | 30.56 ± 4.57 | 33.58 ± 3.34 | 1.06 | 28.88 | 3/3/3/3 |
| 10,000 | ZTV | 14.81 ± 2.27 | 13.19 ± 2.62 | 2.05 ± 0.24 | 16.12 ± 2.63 | 29.08 ± 3.80 | 35.02 ± 4.87 | 1.06 | 28.88 | 3/3/3/3 |
| 100,000 | B+ tree | 1.73 ± 0.30 | 2.65 ± 0.52 | – | 5.47 ± 3.74 | 4.11 ± 1.19 | – | 3.22 | 18.26 | 4 |
| 100,000 | Merkle tree | 18.38 ± 2.09 | 31.67 ± 6.43 | – | 32.08 ± 9.32 | 43.25 ± 6.12 | – | 21.09 | 39.91 | 18 |
| 100,000 | MB-tree | 18.97 ± 1.22 | 22.76 ± 4.56 | – | 26.62 ± 4.60 | 37.77 ± 5.60 | – | 10.59 | 29.02 | 4 |
| 100,000 | ZTV (no cache) | 24.52 ± 2.08 | 25.31 ± 5.58 | – | 41.29 ± 14.80 | 55.95 ± 15.90 | 530.97 ± 103.25 | 10.59 | 29.02 | 4/4/4/4 |
| 100,000 | ZTV | 24.95 ± 2.21 | 28.40 ± 7.94 | 4.98 ± 1.42 | 32.00 ± 3.17 | 53.93 ± 13.43 | 499.79 ± 58.68 | 10.59 | 29.02 | 4/4/4/4 |
