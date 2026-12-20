# C5 · System comparison on the public benchmark

20 December 2026 · [Session handoff](../HANDOFF-20261220.md) · [Benchmark](../dataset/README.md) · [Earlier results](../results/README.md) · [Analysis](results/analysis.json) · [Logs](results/logs/)

This compares retrieval systems on WDC-B Small: seven lexical systems, seven open encoders and four hosted embedding models used frozen, and four fine-tuning arms on two encoders, including a new control, with learning curves. Every system uses the benchmark's 500 test queries, its 5,000 candidates and its scoring with adverse ties. Only public data was used, and no setting was chosen from the test results.

## Findings

1. **Table B contains the query's own offer.** For 417 of the 500 test queries, table B holds a record identical to the query in title, brand, description and price, and that record isn't the labelled match. Every system ranks it first, so under the benchmark's metric hits@1 can't exceed 83. Hits@1 therefore measures little.
2. **Plain BM25 on normalised tokens beats frozen MiniLM at every cutoff:** 374 against 342 at k=10, with 57 queries better and 25 worse (p=0.0005). Of seven open encoders used frozen, only e5-small (379) matches BM25. The larger mpnet-base (332) and bge-base (349) are no better than the small models.
3. **Hosted models used frozen lead untrained systems:** 400–418 at k=10. Gemini embedding 2 reaches 349 at k=5, against 294 for BM25.
4. **At 32 updates, labelled negatives help MiniLM, and not merely through larger batches.** A new control, sc_rand, adds as many random candidates as hard adds labelled negatives. At k=10 over five seeds, sc_rand ties sc at 19 better and 19 worse, while hard beats sc_rand by 35 to 13 (p=0.002). On bge-small, the three arms don't differ at 32 updates.
5. **The 32-update advantage disappears with longer training.** By 512 updates, MiniLM sc, sc_rand and hard reach 415–418 at k=10 and don't differ (hard against sc: 29 better, 29 worse). On bge-small at 512 updates, hard (423) and sc_rand (419) both beat sc (412): candidate count helps, and labels add nothing measurable.
6. **Dropout self-supervision collapses with more training.** It peaks at 32 updates, then falls below frozen on both encoders: MiniLM at k=10 drops from 360 at 32 updates to 290 at 512 (p=4e-10 against frozen).
7. **Fine-tuned models catch up with hosted models at k=10 but not at k=5.** At 512 updates, bge-small hard (423) and MiniLM hard (416) don't differ from Gemini at k=10 (p=0.62 and 0.4). Gemini remains ahead at k=5 against MiniLM (349 against 326, p=0.018).
8. **Combining systems beats either part at the same candidate budget; score fusion does not.** At about 7 candidates per query:
   - Union of the top 5 from BM25 and from 32-update hard MiniLM finds 368. The better part alone, MiniLM's top 7, finds 357.
   - Union of BM25 and Gemini finds 382, against 373 for Gemini's top 7.

   Reciprocal-rank fusion of the same pairs is no better than the stronger part.

## Setup

- **Data:** WDC-B Small at the pinned revision and digest of [benchmark.py](../dataset/benchmark.py). Queries, candidates and the training pool are unchanged. All text is the title only.
- **Benchmark metric:** hits@k of the labelled match under adverse ties, with scores rounded to six decimals.
- **Copy-neutral metric:** the same, except table-B records identical to the query in all four fields are ignored. There are 417 of these, at most one per query. Both metrics appear below.
- **Development split:** 1,628 queries for choosing among untrained systems. It takes validation left records that are not test queries. Their positives are all labelled train and validation positives (5,740), and queries with any positive among the test targets are dropped. Validation left records also occur in training (3,215 of 3,226 validation positives), so this split is not used for trained systems.
- **Choice rule:** fixed before any combination was scored. Within each family, the system with the highest copy-neutral development hits@10 enters the combinations. That gave bm25_norm, e5-small and Gemini embedding 2. The learned partner was fixed in advance as hard at 32 updates.
- **Tests:** exact two-sided sign tests on per-query hits, averaged over seeds, reported as better/worse counts. They are not corrected for multiplicity. Over this many comparisons, treat p between 0.01 and 0.05 as suggestive.

### Systems

- **Lexical** ([lexical.py](lexical.py)):
  - trigram, bm25, exact and reciprocal-rank fusion (constant 60) copy [replay.py](../replay.py), the private pilot's classical routes, without retuning (BM25 k1 1.2, b 0.75).
  - The `_norm` variants apply one fixed normalisation: NFKC, lowercase, alphanumeric tokens.
- **Open encoders, frozen** ([frozen_local.py](frozen_local.py)), with pinned commits and file digests in [models/](models/):
  - all-MiniLM-L6-v2, all-MiniLM-L12-v2, all-mpnet-base-v2
  - bge-small-en-v1.5, bge-base-en-v1.5
  - e5-small-v2, with the `query: ` prefix
  - gte-small

  Each uses its own pooling and is truncated at 48 tokens as in the benchmark. Repeating every model at 128 tokens changed hits by at most 3, so truncation does not matter here.
- **Hosted models, frozen** ([hosted.py](hosted.py)), called through OpenRouter on 4,899 deduplicated public titles:
  - text-embedding-3-large
  - voyage-4-large
  - embed-v4
  - gemini-embedding-2

  Titles were sent whole, with no other text. Vectors are cached locally; per-call provider, tokens and cost are in [results/hosted](results/hosted/). In total they used 386,320 tokens and cost USD 0.055. Hosted models are not versioned, so the stored ranks are the record.
- **Fine-tuning** ([train.py](train.py)): benchmark.py's training, with the same seeding, deterministic settings, loss, optimiser, learning rate and batches().
  - **New arm, sc_rand:** sc's queries and positives plus, for each query that hard would give a labelled negative, one uniformly random training-pool right record that is not its positive. Batch size matches hard (64 candidates against sc's 32).
  - **Learning curves:** checkpoints at 32, 64, 128, 256 and 512 updates within one run. With a constant learning rate, the 32-update checkpoint is the 32-update run.
  - **Encoders:** MiniLM (mean pooling, seeds 41–45) and bge-small (CLS pooling, seeds 41–43), on one Tesla T4 with the same container as the earlier GPU run. bge-small's 32-update arms also ran on CPU.

## Untrained systems

| System | @1 | @3 | @5 | @10 | @50 | Copy-neutral @1 | Copy-neutral @10 | Development @10 of 1,628 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| exact_norm | 9 | 28 | 28 | 29 | 29 | 27 | 29 | 104 |
| trigram (pilot) | 43 | 221 | 274 | 366 | 484 | 169 | 371 | 1,416 |
| word_dice_norm | 44 | 214 | 275 | 361 | 488 | 170 | 373 | 1,438 |
| bm25 (pilot) | 33 | 188 | 243 | 315 | 433 | 138 | 325 | 1,327 |
| **bm25_norm** | 45 | 236 | 294 | 374 | 490 | 183 | 386 | **1,481** |
| fusion (pilot) | 31 | 214 | 261 | 337 | 467 | 142 | 344 | 1,402 |
| fusion_norm | 46 | 231 | 285 | 370 | 492 | 169 | 382 | 1,463 |
| MiniLM-L6 | 38 | 202 | 260 | 342 | 474 | 154 | 349 | 1,371 |
| MiniLM-L12 | 37 | 195 | 261 | 343 | 473 | 148 | 348 | 1,361 |
| mpnet-base | 36 | 171 | 243 | 332 | 468 | 129 | 342 | 1,329 |
| bge-small | 39 | 201 | 276 | 356 | 481 | 154 | 368 | 1,398 |
| bge-base | 43 | 211 | 271 | 349 | 486 | 173 | 361 | 1,408 |
| **e5-small** | 43 | 224 | 292 | 379 | 487 | 175 | 386 | **1,455** |
| gte-small | 44 | 218 | 287 | 362 | 484 | 164 | 371 | 1,411 |
| text-embedding-3-large | 47 | 239 | 310 | 400 | 492 | 187 | 412 | 1,490 |
| voyage-4-large | 47 | 261 | 319 | 418 | 491 | 205 | 425 | 1,511 |
| embed-v4 | 51 | 251 | 322 | 400 | 494 | 196 | 406 | 1,483 |
| **gemini-embedding-2** | 52 | 273 | 349 | 414 | 498 | 210 | 424 | **1,522** |

Bold marks the choice within each family. The 95% bootstrap interval for hits@10 is about ±18 for a single system: 355–392 for bm25_norm, 398–430 for Gemini.

**Paired at k=10:**

| Comparison | Better/worse | p |
| --- | ---: | ---: |
| bm25_norm vs frozen MiniLM | 57/25 | 0.0005 |
| e5-small vs frozen MiniLM | 49/12 | 2e-6 |
| Gemini vs bm25_norm | 67/27 | 5e-5 |

## Fine-tuning at 32 updates

Mean hits over seeds, with sample standard deviation.

| T4 GPU | Seeds | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MiniLM frozen | – | 38 | 202 | 260 | 342 | 474 |
| MiniLM dropout | 5 | 40.4 ±1.8 | 210.8 ±2.9 | 271.6 ±3.4 | 360.4 ±7.5 | 480.6 ±4.4 |
| MiniLM sc | 5 | 46.6 ±0.5 | 242.0 ±4.0 | 311.0 ±0.7 | 394.0 ±5.1 | 491.2 ±1.8 |
| MiniLM sc_rand | 5 | 46.6 ±0.5 | 244.2 ±3.6 | 315.0 ±2.8 | 393.8 ±5.5 | 491.6 ±1.8 |
| MiniLM hard | 5 | 46.4 ±1.1 | 251.2 ±2.6 | 320.6 ±2.4 | 401.4 ±5.8 | 489.8 ±1.1 |
| bge-small frozen | – | 39 | 201 | 276 | 356 | 481 |
| bge-small dropout | 3 | 47.0 ±1.0 | 242.0 ±2.6 | 301.7 ±0.6 | 383.3 ±4.0 | 490.0 ±1.0 |
| bge-small sc | 3 | 46.3 ±2.1 | 250.7 ±3.8 | 314.7 ±2.5 | 400.7 ±4.0 | 488.7 ±0.6 |
| bge-small sc_rand | 3 | 47.3 ±1.5 | 251.3 ±2.1 | 314.3 ±3.5 | 400.0 ±4.6 | 488.7 ±0.6 |
| bge-small hard | 3 | 46.7 ±0.6 | 249.0 ±0.0 | 319.0 ±3.0 | 403.3 ±1.2 | 488.7 ±0.6 |

| Paired, better/worse | MiniLM @5 | MiniLM @10 | bge-small @5 | bge-small @10 |
| --- | ---: | ---: | ---: | ---: |
| hard vs sc | 45/18, p 0.0009 | 35/17, p 0.018 | 20/15 | 14/9 |
| sc_rand vs sc | 27/11, p 0.014 | 19/19 | 13/13 | 10/12 |
| hard vs sc_rand | 39/16, p 0.003 | 35/13, p 0.002 | 19/11 | 16/9 |
| dropout vs frozen | 57/41 | 54/37 | 55/25, p 0.001 | 51/21, p 0.0005 |

The bge-small CPU runs agree: at k=10, sc 401.0, sc_rand 400.7, hard 405.7 and dropout 386.0. Copy-neutral results are in [analysis.json](results/analysis.json) and give the same ordering.

## Learning curves

Hits@10, mean over seeds. All runs are on the T4 GPU.

| Updates | 32 | 64 | 128 | 256 | 512 |
| --- | ---: | ---: | ---: | ---: | ---: |
| MiniLM sc | 394.0 | 400.8 | 404.6 | 410.8 | 415.0 |
| MiniLM sc_rand | 393.8 | 405.2 | 409.0 | 409.6 | 417.8 |
| MiniLM hard | 401.4 | 406.6 | 412.8 | 414.6 | 416.2 |
| MiniLM dropout | 360.4 | 352.8 | 321.0 | 302.4 | 290.0 |
| bge-small sc | 400.7 | 399.7 | 406.0 | 409.7 | 412.3 |
| bge-small sc_rand | 400.0 | 402.0 | 406.7 | 415.0 | 419.3 |
| bge-small hard | 403.3 | 405.7 | 407.7 | 418.3 | 423.3 |
| bge-small dropout | 383.3 | 381.7 | 361.0 | 338.0 | 325.0 |

**Paired at k=10:**

| Comparison | Encoder, updates | Better/worse | p |
| --- | --- | ---: | ---: |
| hard vs sc | MiniLM, 128 | 35/12 | 0.001 |
| hard vs sc | MiniLM, 512 | 29/29 | 1 |
| hard vs sc | bge-small, 512 | 37/13 | 0.0009 |
| sc_rand vs sc | bge-small, 512 | 28/11 | 0.01 |
| hard vs sc_rand | bge-small, 512 | 21/16 | 0.51 |
| 512 vs 32 updates | MiniLM sc | 62/25 | 9e-5 |
| 512 vs 32 updates | MiniLM hard | 57/41 | 0.13 |
| bge-small hard vs MiniLM hard | 512 | 57/32 | 0.011 |
| dropout vs frozen | MiniLM, 512 | 48/131 | 4e-10 |

Results at k=5 follow the same pattern with smaller gaps: MiniLM at 512 updates gives sc 319, sc_rand 322 and hard 326. Copy-neutral hits@10 at 512 updates: MiniLM hard 425.0, bge-small hard 433.3, Gemini 424.

On the T4, 512 updates took 51 s for MiniLM hard and 98 s for bge-small hard. Peak allocation was 1.1 GB and 2.0 GB, and the device peaked at 2.3 GB of 15 GB. The whole job billed 2,633 s.

## Fine-tuned against hosted

| Comparison | @5 | @10 |
| --- | --- | --- |
| Gemini vs MiniLM hard, 32 updates (CPU) | 71/39, p 0.003 | 57/40, p 0.1 |
| Gemini vs MiniLM hard, 512 updates | 91/61, p 0.018 | 62/52, p 0.4 |
| Gemini vs bge-small hard, 512 updates | 74/54, p 0.09 | 48/54, p 0.62 |
| MiniLM hard, 512 updates vs bm25_norm | 96/56, p 0.002 | 75/39, p 0.001 |

## Combining systems

The union keeps each system's top `cap` candidates, ties included, as the pilot's `union_with_ties` does. It is compared with each part's hits at the union's mean candidate count, rounded. MiniLM hard is the three 32-update CPU runs.

| Union | Cap | Mean candidates | Union hits | Part A at same budget | Part B at same budget |
| --- | ---: | ---: | ---: | ---: | ---: |
| bm25_norm + MiniLM hard | 5 | 6.9 | 368.3 | 334 | 357.3 |
| bm25_norm + MiniLM hard | 10 | 13.8 | 435.3 | 411 | 426.7 |
| bm25_norm + Gemini | 5 | 7.0 | 382 | 334 | 373 |
| bm25_norm + Gemini | 10 | 13.8 | 446 | 411 | 441 |
| Gemini + MiniLM hard | 5 | 6.8 | 384.7 | 373 | 357.3 |
| bm25_norm + e5-small | 5 | 6.7 | 347 | 334 | 334 |
| bm25_norm + e5-small | 10 | 13.2 | 419 | 402 | 403 |

Reciprocal-rank fusion of the same pairs ranks at or below the stronger part. For example, at k=10, bm25_norm + Gemini gives 409 against Gemini's 414, and bm25_norm + MiniLM hard gives 390.7 against 399.7.

**Unique finds at k=10,** as expected counts over seed pairings:

| Pair | Only A | Only B | Both | Neither |
| --- | ---: | ---: | ---: | ---: |
| bm25_norm / MiniLM hard | 29 | 55 | 345 | 71 |
| bm25_norm / Gemini | 27 | 67 | 347 | 59 |
| Gemini / MiniLM hard | 48 | 34 | 366 | 52 |

## Reproducibility

- **The harness matches benchmark.py.** On CPU, sc, hard and dropout seed 41 give byte-identical encoders, hits and final loss ([cpu-validation](results/runs/cpu-validation/)).
- **The GPU curves extend the earlier runs exactly.** The T4 32-update checkpoints for seeds 41–43 are byte-identical to the earlier T4 fixed-branch encoders (9 of 9).
- **Frozen MiniLM reproduces** 38/202/260/342/474 on CPU, on GPU, and in a CPU environment rebuilt after a restart.
- **Stored checkpoints are consistent.** Rescoring the nine stored CPU encoders reproduces their earlier ranks.
- **The committed code is what ran.** It was formatted after the runs. The GPU bundle's common.py, encoders.py, train.py and benchmark.py parse to the same syntax trees as the committed files.
- **The GPU job ran cleanly.** Every model file matched its manifest digest ([model fetch](results/logs/gpu-model-fetch.txt)), and every step exited 0 ([status](results/logs/gpu-job-status.txt)).
- **Environments:**
  - GPU: Python 3.12.10, torch 2.8.0+cu129, transformers 4.57.3 ([versions](results/logs/gpu-versions.json)).
  - CPU: Python 3.12.14, torch 2.8.0+cpu, transformers 4.57.3, numpy 2.5.5 ([freeze](results/logs/cpu-venv-freeze.txt)).

## Limits

- **Test-set reuse:** the 500 test queries have now been examined many times, and the p-values are uncorrected. Effects with p above about 0.005 need confirmation on fresh data.
- **The designated-match metric still undercounts relevant offers:**
  - Identical copies are handled by the copy-neutral metric.
  - Cluster siblings and labelling noise remain: cluster ids disagree with labels for 213 test pairs.
- **Training settings are fixed:** learning rate, temperature and batch size were not varied. 512 updates touch each training query about six times. No step count is selected here; the curves describe behaviour only.
- **The sc_rand control is one specific design.** It matches hard's candidate count with uniformly random pool records, which are easier than labelled negatives. A control drawing similar but unlabelled records would separate difficulty from labels.
- **Hosted results describe the models served on 20 December 2026.** Providers may change them.
- **This is product retrieval.** The private pilot's job-posting task differs in text, language and duplication. These results say which kinds of system to test there, not what will win.

## Assessment

- Simple lexical matching with sensible normalisation is a strong baseline here, and most small frozen encoders do not beat it.
- Supervised fine-tuning gives the largest gain available without hosted models. More updates keep helping up to 512, while dropout self-supervision gets worse.
- Labelled negatives mainly speed up learning. At the benchmark's 32 updates they add a real gain beyond batch size for MiniLM, but with longer training extra random candidates do as well.
- Taking candidates from two complementary systems, lexical and learned, or lexical and hosted, gives more matches per candidate than either alone. That supports the pilot's union design. Rank fusion does not.
- For the pilot, test these in order:
  1. BM25 with normalisation, against the existing classical union.
  2. A union of the classical route with a fine-tuned encoder trained for more than 32 updates.
  3. A hosted embedder, only if its cost and data-sharing terms suit private job postings. This comparison sent only public product titles.

## Files

Code: [common.py](common.py), [lexical.py](lexical.py), [encoders.py](encoders.py), [frozen_local.py](frozen_local.py), [hosted.py](hosted.py), [train.py](train.py), [trained_cpu.py](trained_cpu.py), [analyze.py](analyze.py), [sagemaker-job.sh](sagemaker-job.sh).

Results:

- [results/systems](results/systems/): one file per untrained system and stored CPU encoder, holding test, copy-neutral and development ranks.
- [results/runs](results/runs/): train.py outputs with ranks at every checkpoint and 32-update encoder digests.
- [results/analysis.json](results/analysis.json): every table above, the tests at all cutoffs and both metrics, and bootstrap intervals.

No weights, vectors, private data or account details are included.
