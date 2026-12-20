# C5 · Public benchmark results

20 December 2026 · [Benchmark and handoff](../dataset/README.md) · [Per-run data](cpu-runs.json) · [Data audit](data-audit.json) · [Logs](logs/) · [Tools](tools/)

The handoff from c9b00b4 was executed. The pinned code ran unchanged, using a CPU mirror of gpu.sh that differs only in `--device cpu` and the omitted CUDA assertion. The experimental branch with corrections ran the same way. No weights, private data or recruitment records are included. Exploratory results, not to be tuned against.

## GPU status

No GPU run has completed. EC2 G-family on-demand and Spot quotas are zero, and an earlier increase request closed without effect. A managed GPU training job in the project Region waited 14 minutes for L4 capacity and was stopped unbilled. A T4 job was then submitted. Its results will be added here if it completes. GPU model, GPU runtime and peak GPU memory are therefore unmeasured.

## Environment

Intel Core Ultra 5 125H laptop, four torch threads, en_GB.UTF-8. Python 3.12.14, torch 2.8.0+cpu, transformers 4.57.3, numpy 2.5.5, tokenizers 0.22.2, safetensors 0.8.0, huggingface-hub 0.36.2 ([freeze](logs/cpu-pip-freeze.txt)). The archive digest and all six MiniLM digests verified. The model files are also served by commit 1110a243fdf4706b3f48f1d95db1a4f5529b4d41.

## Hits out of 500 · pinned code

Trained arms show mean (range, sample sd) over seeds 41, 42 and 43.

| Arm | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen | 38 | 202 | 260 | 342 | 474 |
| sc | 46.7 (46–48, 1.2) | 243.7 (243–244, 0.6) | 312.7 (310–316, 3.1) | 389.3 (388–390, 1.2) | 491.3 (489–493, 2.1) |
| hard | 46.7 (46–47, 0.6) | 248.0 (247–250, 1.7) | 321.0 (319–324, 2.6) | 402.3 (400–406, 3.2) | 491.3 (491–492, 0.6) |
| dropout | 39.7 (39–40, 0.6) | 212.7 (210–216, 3.1) | 270.7 (268–275, 3.8) | 358.7 (355–363, 4.0) | 481.0 (480–482, 1.0) |

Per-run values are in [cpu-runs.json](cpu-runs.json). As rates, frozen is 0.076, 0.404, 0.520, 0.684 and 0.948. The hard mean is 0.093, 0.496, 0.642, 0.805 and 0.983.

**Agreement with [cpu-results.json](../dataset/cpu-results.json).** Frozen and hard seed 41 match at every cutoff. The hard last loss matches to the last digit (0.3661607503890991). The only difference is the frozen steps field. The file says 0, but this code writes 32 and rejects `--steps 0`, so the committed file came from another revision.

## Experimental branch

All frozen, sc and dropout encoders are byte-identical to the pinned run, with identical hits. Hard now trains on the same queries and positives as sc.

| hard, paired sampling | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mean (range, sd) | 45.7 (45–46, 0.6) | 247.3 (245–250, 2.5) | 320.7 (320–322, 1.2) | 399.7 (397–402, 2.5) | 490.7 (490–491, 0.6) |
| hard − sc by seed | 0, 0, −3 | +4, +6, +1 | +10, +10, +4 | +7, +12, +12 | −1, −2, +1 |

## Paired per-query tests

Ranks were recomputed from the preserved encoders with the evaluate() procedure. All 20 runs reproduce their metrics. The test is exact two-sided sign on queries where arms differ. Seed-averaged comparisons count queries better and worse over the three seeds.

| Comparison | @1 | @3 | @5 | @10 | @50 |
| --- | --- | --- | --- | --- | --- |
| sc vs frozen, each seed | p 0.02–0.06 | p ≤ 4e-6 | p ≤ 5e-9 | p ≤ 4e-8 | p ≤ 0.004 |
| hard vs frozen, each seed | p 0.04–0.12 | p ≤ 7e-6 | p ≤ 7e-10 | p ≤ 1e-10 | p ≤ 0.004 |
| dropout vs frozen, each seed | n.s. | n.s. | n.s. | p 0.009–0.14 | n.s. |
| hard vs sc, pinned | 2 / 3 | 25 / 22 | 30 / 14, p 0.023 | 38 / 15, p 0.002 | 5 / 6 |
| hard vs sc, paired branch | 1 / 3 | 27 / 20 | 27 / 10, p 0.008 | 29 / 9, p 0.002 | 3 / 5 |

Full output: [pinned](logs/cpu-pinned-paired-tests.txt), [branch](logs/cpu-fixed-paired-tests.txt). Pairing cuts discordant queries at @10 from 23–28 to 14–18 per seed.

## Runtime on CPU

Mean (range) wall seconds per process. Training runs from optimizer creation to save. Evaluation runs from model.eval() to exit.

| Arm | Train | Evaluate | Process |
| --- | ---: | ---: | ---: |
| frozen | – | 25.5 | 28.1 |
| sc | 36.4 (35.1–37.8) | 23.6 (21.6–25.8) | 63.1 (59.6–66.8) |
| hard | 52.0 (50.2–55.2) | 25.6 (25.2–25.9) | 80.4 (78.5–83.8) |
| dropout | 40.0 (36.1–42.3) | 32.7 (30.7–34.3) | 75.8 (73.1–78.5) |

The ten processes took 11.6 minutes. Times came from a measurement-only [hook](tools/sitecustomize.py). The branch records them itself.

## Defects

The [dataset README](../dataset/README.md#experimental-corrections) lists the corrections.

1. Frozen metadata recorded 32 updates instead of 0.
2. The committed CPU results came from another revision.
3. Decoding depended on the locale.
4. sc and hard sampling was unpaired.
5. CUDA had no determinism or TF32 controls.
6. The launcher did not verify versions, runtime or memory.
7. The model was fetched from an unpinned revision.

## Methodological limits

- Hard batches contain about twice the right records of sc batches. Pairing does not separate label information from candidate count. A control adding the same number of random right records would.
- Designated-match scoring undercounts other relevant offers. 311 designated right records share a cluster with another table-B record. 28 have exact duplicate titles in table B, capping hits@1 near 472 under adverse ties.
- 189 test positives cross cluster_id and 24 negatives share it. 44 test query titles and 19 designated right titles occur verbatim in training text. 136 of 10,000 titles exceed 48 tokens.
- 32 updates of 32 queries touch at most about 18% of the 5,564 positives. Validation pairs are unused. This test set has now been examined repeatedly. The @5 and @10 hard − sc results pass Bonferroni over five cutoffs, but other comparisons are uncorrected.
- Seed ranges measure training variation only. Trained GPU runs should not reproduce CPU values exactly, because CUDA dropout uses another random stream.

## Assessment

- Supervised title fine-tuning gains 42–61 designated matches over frozen MiniLM at k from 3 to 10, with seed sd of 1–3.
- Labelled negatives add about 8–10 more at k of 5 and 10 only. Part of that may come from extra in-batch candidates.
- Dropout self-supervision is weak. Its loss falls near 0.005 within 32 updates.
- These public results show the training code works. The small learned gains in the [private continuity pilot](../learn/README.md) more probably reflect that task's data than a training defect. That supports keeping the classical union as the default there.
- A full suite takes about 12 minutes on a laptop CPU. A GPU adds CUDA-path, determinism and cost verification, not a different conclusion.
