# C5 · Dataset audit and GPU experiment

20 December 2026 · [Earlier continuity pilot](../learn/README.md) · [Public control](benchmark.py) · [CPU results](cpu-results.json)

## Recruitment snapshot

Read-only extracts from Graduate Job Watch. Keep the JSON and all annotated derivatives private. [Queries](extract.sql) use the first two outputs as inputs to [the builder](recruitment.py). Use a single read-only snapshot when exporting. The initial data came from paginated reads with aggregate counts checked separately. Export each query as one JSON array of row arrays. The dense keys only identify histories within a snapshot. Do not join different snapshots on these keys.

Run in a private work directory with CODE set to this repository directory. Use a fresh output path.

```sh
python "$CODE/recruitment.py" histories.json boards.json review-v1
```

| Adjacent versions | Count | Use |
| --- | ---: | --- |
| Same normalised title, location and fingerprint | 5,761 | Skip repeated training signal |
| Only fingerprint changed | 601 | Revisit when including text |
| Location changed with stable title | 135 | Review scope and reassignment |
| Title changed, same substantial text fingerprint | 92 | Weak continuity candidates |
| Title changed, other fingerprint outcome | 71 | Review for replacement or genuine editing |

Total 6,660 transitions across 4,309 histories with 10,969 versions. A fingerprint matches the first 16 hex characters of MD5 of description text over 300 characters. Short or missing text has no fingerprint. An unchanged projection can hide other edits. The 298 title or location changes cover 266 keys. Employer-grouped review folds contain 71, 56, 57, 57 and 57 changes. This expanded snapshot differs from the 23-employer pilot.

For 295 changes there was another earlier key with a shared title token. The nearest one by title and location token overlap joins the review queue as a possible hard negative. These are 295 review rows, possibly repeated pairs. Never label different keys as negatives automatically. A separate check of four Lloyds Workday boards found 17 candidate pairs by numeric requisition stem. All had identical titles and different raw description fingerprints. These are one employer and one provider. Do not extrapolate to cross-provider identity.

For the 71 concurrent title and description changes, 43 had at least 0.90 Dice overlap of simple text terms on the first 20,000 characters. Both earlier replay misses were below 0.51. Score alone cannot establish a replacement.

### Labelling protocol

Keep listing continuity and opportunity identity as separate targets. In review.jsonl and boards.jsonl record same, different or unresolved for the specified relation and cite versioned evidence. Verify the employer, intake, location, application destination and source history. Investigate generic portals and key reuse. Withhold unresolved examples and label conflicts from binary evaluation. Confirm possible hard negatives independently. Sample additional pairs outside this token-overlap strategy to measure misses. Keep test employers and subsequent recruitment cycles outside training. The private snapshot is a review set. No verified cross-provider benchmark exists here yet.

## Public control

The [SC-Block authors' repository](https://github.com/wbsg-uni-mannheim/SC-Block/tree/41d1bb3c616e2f24ac877b38aa3205bdbad33771) supplies WDC-B Small. Download on demand with pinned revision and digest. No dataset redistribution. This is a custom product retrieval task using record titles only. IDs join rows and never enter model text.

Each of 500 positive test pairs defines a query and one designated right record among all 5,000. Use pair labels. Equality of the two record tables' cluster_id fields disagrees with 213 test pair labels. Exclude train pairs touching either endpoint of any test row on its respective side. This leaves 5,564 positives and 8,781 negatives. Validation pairs are unused. Record disjointness does not establish product-disjointness. Other relevant offers can exist. Count the designated match using adverse tie-breaking. This is not the paper's metric or a replication.

| CPU arm | Hits@1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen MiniLM | 38 | 202 | 260 | 342 | 474 |
| Supervised with sampled labelled negatives | 47 | 250 | 320 | 401 | 491 |

Single seed 41, 32 updates for the trained arm. Python 3.12, torch 2.8.0+cpu, transformers 4.57.3. The comparison combines fine-tuning and negative selection. Isolate them by comparing sc and hard across seeds. The name hard means the pool of benchmark-labelled negatives, with no additional hardness guarantee. The sc arm uses multi-positive in-batch training. The dropout control uses two stochastic encodings of the same left title sampled from the positive training pool. It does not implement UCL-Blocker. Some in-batch negatives can be unlabelled matches. Keep the test results exploratory. Do not tune on this test and then claim independent evaluation.

## GPU handoff

Use an existing approved GPU machine with CUDA PyTorch and Python 3.12. Keep CUDA PyTorch installed. Use a clean virtual environment with access to that PyTorch installation. Install transformers==4.57.3. From the checkout root run the following. No private data or database credentials are required.

```bash
export CODE="$PWD/docs/c5/dataset"
work=$(mktemp -d)
echo "$work"
cd "$work"
bash "$CODE/gpu.sh" | tee summary.log
```

Enable pipefail in the invoking shell when using tee. The launcher verifies CUDA, Python 3.12 and transformers 4.57.3, records the commit, packages and nvidia-smi output in environment.txt, samples device memory to gpu-samples.csv, fetches checksum-pinned model files and data, runs four tests and executes one frozen evaluation plus nine full-encoder runs over three seeds. Use a new working directory each time. Outputs are local run directories with metrics and trained encoders. The launcher never provisions or terminates AWS resources. CPU arms and tests passed here. CUDA execution still needs verification.

### Experimental corrections

Branch exp/c5-benchmark-fixes, based on c9b00b4. Found while preparing the GPU handoff. Metrics, paired tests, runtime and GPU status are in [results](../results/README.md).

1. Frozen metadata. The launcher omits --steps for the frozen arm, so metrics.json recorded the default 32 although no update ran. The committed CPU results show 0, which the pinned parser rejects, so that file came from another revision. Its hits reproduce exactly with the pinned code, and the hard arm's last loss matches to the last digit. Frozen runs now record 0.
2. Text decoding. Archive members were decoded with the locale default encoding. Both record tables contain non-ASCII titles. Decoding is now explicit UTF-8, identical to the earlier behaviour under a UTF-8 locale.
3. Unpaired arms. Labelled-negative draws shared the query generator, so after the first update sc and hard trained on different queries and positives for the same seed. Negatives now use a separate generator. Queries and positives are identical across sc, hard and dropout and unchanged from the original order. Dropout masks still differ because batch shapes differ. Hard batches also hold roughly twice as many right records, so this pairing does not separate label information from candidate count.
4. GPU numerics. There were no determinism or TF32 controls. Runs now request deterministic algorithms with warnings only, set CUBLAS_WORKSPACE_CONFIG on CUDA, disable cuDNN autotuning and TF32, and record these settings.
5. Provenance and cost. The launcher checked only CUDA. See the handoff above. Each metrics.json also records synchronised model load, training and evaluation seconds, allocator peaks per phase, environment and the encoder digest. Model files come from a fixed Hugging Face commit instead of main. The same digests decide acceptance.

CPU regression, torch 2.8.0+cpu, Python 3.12.14, transformers 4.57.3, numpy 2.5.5: frozen, all sc and all dropout encoders are byte-identical to the pinned code, with identical hits. Only hard changes. The same holds on a Tesla T4 with torch 2.8.0+cu129, and same-seed GPU repeats are byte-identical under both versions.

| Paired hard − sc | @1 | @3 | @5 | @10 | @50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Seed 41 | 0 | +4 | +10 | +7 | −1 |
| Seed 42 | 0 | +6 | +10 | +12 | −2 |
| Seed 43 | −3 | +1 | +4 | +12 | +1 |

Other limits remain. With adverse ties, 28 designated right titles duplicated elsewhere in table B cannot score at k=1. 44 test query titles occur verbatim in training text. 136 of 10,000 titles exceed 48 tokens. Seeds measure training variation over one fixed test set.

### Prompt for the worker

Check out the specified commit of keremnv/grad-job-tracker. Read docs/c5/dataset/README.md. Run only its public GPU handoff on the existing authorised GPU. Do not provision resources, upload weights, use private recruitment data or change deployment. Stop if CUDA is unavailable. Record the commit, device, package versions, elapsed time and all ten metrics files. Report mean and range of hits at each cutoff across seeds, compare supervised training with and without labelled negatives, and identify any reproducibility failures. Keep work local and return the results to me. Do not tune against this test set.
