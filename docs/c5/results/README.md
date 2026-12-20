# C5 · Public benchmark results

20 December 2026 · [Benchmark and handoff](../dataset/README.md) · [System comparison](../compare/README.md) · [Session handoff](../HANDOFF-20261220.md) · [GPU runs](gpu-runs.json) · [CPU runs](cpu-runs.json) · [Data audit](data-audit.json) · [Logs](logs/) · [Tools](tools/)

The handoff from c9b00b4 ran unchanged through gpu.sh on one NVIDIA T4. It also ran on CPU through a mirror that differs only in `--device cpu` and the omitted CUDA assertion. The experimental branch with corrections ran both ways. No weights, private data or recruitment records are included. Exploratory results, not to be tuned against.

## Execution

**GPU.** One managed training job on an ml.g4dn.xlarge with a Tesla T4: 15,360 MiB, compute capability 7.5, driver 595.112.13. It used the AWS PyTorch 2.8.0 training container: Python 3.12.10, torch 2.8.0+cu129, CUDA 12.9, cuDNN 9.10.2. A clean virtual environment over that installation added transformers 4.57.3, tokenizers 0.22.2, safetensors 0.8.0 and huggingface-hub 0.36.2. Container numpy was 2.4.6 and the locale C.UTF-8 ([versions](logs/gpu-versions.json), [packages](logs/gpu-venv-freeze.txt)).

The job ran these steps in order, with 706 billable seconds in total ([status](logs/gpu-job-status.txt)):

- pinned gpu.sh, exit 0 in 122.7 s, three tests passed
- branch gpu.sh, exit 0 in 127.5 s, four tests passed
- same-seed repeats of frozen, sc 41 and hard 41 under each version
- per-query rank recomputation on the GPU

EC2 GPU quota was zero, and no L4 training capacity appeared within 14 minutes, hence the T4.

**CPU.** Intel Core Ultra 5 125H laptop, four torch threads, en_GB.UTF-8. Python 3.12.14, torch 2.8.0+cpu, transformers 4.57.3, numpy 2.5.5, tokenizers 0.22.2, safetensors 0.8.0, huggingface-hub 0.36.2 ([freeze](logs/cpu-pip-freeze.txt)).

The archive and all six MiniLM digests verified on both devices. The model files are also served by commit 1110a243fdf4706b3f48f1d95db1a4f5529b4d41.

## Hits out of 500 · pinned code

Trained arms show mean (range, sample sd) over seeds 41, 42 and 43, with designated matches under adverse ties.

| T4 GPU | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen | 38 | 202 | 260 | 342 | 474 |
| sc | 46.7 (46–47, 0.6) | 241.3 (235–245, 5.5) | 311.3 (311–312, 0.6) | 391.3 (389–395, 3.2) | 490.7 (489–493, 2.1) |
| hard | 46.3 (46–47, 0.6) | 247.3 (246–249, 1.5) | 319.7 (316–324, 4.0) | 401.7 (400–403, 1.5) | 492.0 (491–493, 1.0) |
| dropout | 39.7 (38–42, 2.1) | 209.3 (206–212, 3.1) | 271.0 (270–272, 1.0) | 356.0 (354–358, 2.0) | 478.3 (474–483, 4.5) |

| CPU | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen | 38 | 202 | 260 | 342 | 474 |
| sc | 46.7 (46–48, 1.2) | 243.7 (243–244, 0.6) | 312.7 (310–316, 3.1) | 389.3 (388–390, 1.2) | 491.3 (489–493, 2.1) |
| hard | 46.7 (46–47, 0.6) | 248.0 (247–250, 1.7) | 321.0 (319–324, 2.6) | 402.3 (400–406, 3.2) | 491.3 (491–492, 0.6) |
| dropout | 39.7 (39–40, 0.6) | 212.7 (210–216, 3.1) | 270.7 (268–275, 3.8) | 358.7 (355–363, 4.0) | 481.0 (480–482, 1.0) |

| GPU run | @1 | @3 | @5 | @10 | @50 | Last loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| frozen | 38 | 202 | 260 | 342 | 474 | – |
| sc 41 | 47 | 245 | 311 | 395 | 493 | 0.1572 |
| sc 42 | 46 | 235 | 311 | 389 | 490 | 0.1045 |
| sc 43 | 47 | 244 | 312 | 390 | 489 | 0.1089 |
| hard 41 | 47 | 249 | 316 | 400 | 491 | 0.4002 |
| hard 42 | 46 | 247 | 324 | 403 | 493 | 0.2145 |
| hard 43 | 46 | 246 | 319 | 402 | 492 | 0.4527 |
| dropout 41 | 39 | 210 | 270 | 354 | 478 | 0.0067 |
| dropout 42 | 38 | 206 | 272 | 358 | 474 | 0.0051 |
| dropout 43 | 42 | 212 | 271 | 356 | 483 | 0.0029 |

CPU per-run values are in [cpu-runs.json](cpu-runs.json). GPU rates: frozen 0.076, 0.404, 0.520, 0.684 and 0.948; hard mean 0.093, 0.495, 0.639, 0.803 and 0.984.

**GPU against CPU.** Frozen is identical at every cutoff. Trained runs with the same seed differ by −9 to +5 hits, because CUDA dropout draws a different random stream. Arm means differ by at most 3.4 hits.

**Against [cpu-results.json](../dataset/cpu-results.json).** On CPU, frozen and hard seed 41 match at every cutoff, and the hard last loss matches to the last digit. The one difference is the frozen steps field. The file says 0, but this code writes 32 and rejects `--steps 0`, so the committed file came from another revision.

## Experimental branch

On both devices the frozen, sc and dropout encoders are byte-identical to the pinned code, with identical hits. Hard now trains on the same queries and positives as sc.

| hard, paired sampling | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| GPU mean (range, sd) | 46.3 (45–48, 1.5) | 250.0 (248–253, 2.6) | 319.0 (318–320, 1.0) | 399.3 (396–401, 2.9) | 489.7 (488–491, 1.5) |
| GPU hard − sc by seed | +1, −1, −1 | +4, +18, +4 | +9, +8, +6 | +6, +7, +11 | −2, 0, −1 |
| CPU mean (range, sd) | 45.7 (45–46, 0.6) | 247.3 (245–250, 2.5) | 320.7 (320–322, 1.2) | 399.7 (397–402, 2.5) | 490.7 (490–491, 0.6) |
| CPU hard − sc by seed | 0, 0, −3 | +4, +6, +1 | +10, +10, +4 | +7, +12, +12 | −1, −2, +1 |

## Paired per-query tests

Ranks were recomputed from the stored encoders with the evaluate() procedure. All 40 runs reproduce their metrics. Each cell counts queries better / worse when comparing hits over three seeds, with an exact two-sided sign test. Frozen counts once per seed.

| Comparison | @1 | @3 | @5 | @10 | @50 |
| --- | --- | --- | --- | --- | --- |
| hard vs sc, branch, GPU | 3/3 | 32/16, p 0.029 | 32/15, p 0.019 | 30/12, p 0.008 | 5/7 |
| hard vs sc, branch, CPU | 1/3 | 27/20 | 27/10, p 0.008 | 29/9, p 0.002 | 3/5 |
| hard vs sc, pinned, GPU | 2/3 | 32/21 | 35/19, p 0.04 | 33/17, p 0.033 | 8/6 |
| hard vs sc, pinned, CPU | 2/3 | 25/22 | 30/14, p 0.023 | 38/15, p 0.002 | 5/6 |
| sc vs frozen, GPU | 12/3, p 0.035 | 78/26, p 3e-7 | 80/23, p 2e-8 | 71/15, p 7e-10 | 21/6, p 0.006 |
| hard vs frozen, branch, GPU | 14/3, p 0.013 | 80/26, p 1e-7 | 89/23, p 2e-10 | 80/14, p 2e-12 | 21/7, p 0.013 |
| dropout vs frozen, GPU | 10/8 | 47/36 | 52/39 | 47/36 | 14/16 |
| dropout vs frozen, CPU | 9/7 | 48/33 | 55/40 | 46/32 | 14/7 |

Unmarked cells have p above 0.05. Full output is in [GPU](logs/gpu-vs-cpu-comparison.txt) and [CPU](logs/cpu-seed-averaged-tests.txt). Pairing cuts the hard and sc discordance at k=10 on CPU by about a third, from 53 to 38 queries.

## Runtime

Mean wall seconds per process. Training runs from optimizer creation to checkpoint save. Evaluation runs from model.eval() to exit.

| Arm | T4 train | T4 evaluate | T4 process | CPU train | CPU evaluate | CPU process |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| frozen | – | 1.92 | 7.84 | – | 25.5 | 28.1 |
| sc | 2.44 | 1.69 | 10.08 | 36.4 | 23.6 | 63.1 |
| hard | 3.33 | 1.69 | 10.95 | 52.0 | 25.6 | 80.4 |
| dropout | 2.43 | 1.69 | 10.05 | 40.0 | 32.7 | 75.8 |

The complete pinned gpu.sh took 122.7 s on the T4. That includes downloads, audit, tests and ten runs. The ten CPU benchmark processes took 11.6 minutes. On the GPU, process start-up and data loading dominate. The branch's own synchronised timings on the T4 were 0.19 s for model load, 2.55–3.49 s for training and 1.70–1.96 s for evaluation.

## GPU memory

| Measure | frozen | sc | hard | dropout |
| --- | ---: | ---: | ---: | ---: |
| Training peak allocated, branch | – | 870 MiB | 1,102 MiB | 871 MiB |
| Evaluation peak allocated, branch | 178 MiB | 467 MiB | 468 MiB | 467 MiB |
| Peak allocated since start, pinned | 153 MiB | 825 MiB | 1,057 MiB | 824 MiB |
| Peak reserved, pinned | 218 MiB | 920 MiB | 1,139 MiB | 919 MiB |

Model load allocates 86.7 MiB. Device memory sampled every 250 ms, including CUDA context, peaked at 1,279 MiB for pinned and 1,389 MiB for the branch. That is under 10% of the T4. Utilisation peaked at 98%. The branch's deterministic settings cost about 45 MiB of cuBLAS workspace and about 5% of training time, without changing results.

## Reproducibility

- Same-seed GPU repeats matched under both versions: frozen in hits; sc 41 and hard 41 in hits, last loss and encoder bytes. That holds even for the pinned code, which has no determinism controls.
- In this container, matmul TF32 is off by default. cuDNN TF32 is on but unused, because the encoder has no convolutions.
- The CPU pinned results reproduce the committed file, and CPU repeats reproduce across processes.
- CPU and GPU trained runs are not expected to match byte for byte.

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
- 32 updates of 32 queries touch at most about 18% of the 5,564 positives. Validation pairs are unused. This test set has now been examined repeatedly. Only hard versus sc at k=10 passes Bonferroni over five cutoffs on both devices. Other comparisons are uncorrected.
- Seed ranges measure training variation only. Sign tests across queries address the sample of 500 test queries.

## Assessment

- Supervised title fine-tuning gains 39–61 designated matches over frozen MiniLM at k from 3 to 10 on both devices.
- Labelled negatives add a smaller, consistent gain at k=5 and k=10: 4–12 hits per seed with paired sampling and positive in every seed on both devices. They do not help at k=1 or k=50. Part of the gain may come from extra in-batch candidates.
- Dropout self-supervision is not significant at any cutoff. Its loss falls near 0.005 within 32 updates.
- The GPU changes no conclusion. The suite runs in about 2 minutes on a T4 and 12 on a laptop CPU. Peak allocation is about 1.1 GB, and 1.4 GB on the device, so any CUDA GPU with 2 GB or more suffices.
- These public results show the training code works. The small learned gains in the [private continuity pilot](../learn/README.md) more probably reflect that task's data than a training defect. That supports keeping the classical union as the default there.

## Continued work

Branch exp/c5-system-comparison continues from this one. Its additions:

- **compare/README.md:**
  - lexical, frozen open and frozen hosted systems
  - a random-candidates control
  - learning curves to 512 updates
  - a second encoder
- **HANDOFF-20261220.md:** the session's decisions, findings and open items.
