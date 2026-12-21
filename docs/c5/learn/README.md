# C5 · Learned candidate retrieval pilot

20 December 2026 · [Classical replay and data preparation](../README.md) · [Training](train.py) · [Scoring](evaluate.py)

## Question

Can a small locally trained encoder retrieve earlier versions of listings with changed titles for employers excluded from fine-tuning? Check whether adding it to the existing routes buys additional coverage at a useful pair budget. This pilot tests a continuity proxy. A shared posting key can mask a replacement. Keys do not establish cross-source opportunity identity.

## Results

[Raw aggregate scores](scores.txt) · All 30 fine-tuning runs completed locally on CPU. Each cell counts earlier keys retrieved out of 153. Ranges cover seeds, not sampling uncertainty. Ties can increase the candidate count above k.

| Route | Top 1 | Top 3 | Top 5 | Top 10 |
| --- | ---: | ---: | ---: | ---: |
| Title and location trigrams | 106 | 130 | 140 | 144 |
| Frozen MiniLM | 103 | 123 | 133 | 143 |
| SC-inspired | 107–108 | 126–127 | 134–135 | 147 |
| UCL-inspired | 106 | 126 | 132–134 | 143–145 |

The existing full-text plus weighted trigram/fingerprint union recovered 151 with 693 pairs. Adding the learned routes at k=3 or 5 recovered no extra keys. Adding SC at k=10 recovered one extra key in each seed at the cost of 1,050–1,055 additional pairs. UCL at k=10 recovered one extra key in two seeds. This measures candidate volume, not actual Jev calls. No model determined whether a recovered key still represents the same real opportunity.

Keep the classical union as the default. Test learned methods on independently verified pairs across sources with changed wording, using the same inputs for all routes and fixed candidate budgets. Include confusing same-employer negatives and verify intake and location differences before training. The observed gain over frozen MiniLM is small. No inference about the full paper methods follows from these pilot scores.

## Protocol

Reuse the historical replay input (3,444 histories, 23 employers, 153 first normalised title changes). The pool contains the latest strictly earlier version per same-company key. All routes see the same pool. Company, timestamps and keys determine sampling, partitions or scoring labels only. Neural inputs contain normalised title and location. Exact cosine retrieval uses mean-pooled embeddings, with ties retained after rounding to six decimals. No approximate index, model service or live matcher. The classical operational comparator additionally accesses full-text terms and exact description fingerprints. The title and location trigram comparator shares the neural input fields.

Assign employers by descending query count round-robin across five folds, giving 57, 39, 24, 18 and 15 test cases. Model updates exclude histories from test employers. This is an employer split, not a future-time split. Prior analysis used these same queries to explore classical methods, so collect fresh data before selecting production settings. Count queries once per seed. Repeats measure training variation.

All neural arms use sentence-transformers/all-MiniLM-L6-v2. Cache the output of the fifth transformer layer and fine-tune only the last transformer layer. Reinitialise from the same frozen weights per arm and fold. Each run uses 32 updates, 32 pairs per update and AdamW at 0.00004. Three starting seeds (41, 42, 43) are offset by fold. Use normalised full-record vectors for retrieval in all arms.

- Frozen control uses the unchanged encoder.
- SC-inspired weak supervision uses the first and last representations of a posting when different. Of 228 histories with any title or location change, 225 yielded distinct endpoints. Pair members are positives. Other examples in the batch are negatives, masking shared identical endpoints. This is a two-view contrastive loss. It omits the original SC-Block correspondence graph and source-aware sampling. The identifiers are proxies, not verified identity labels.
- UCL-inspired self-supervision starts from distinct initial representations, forming two stochastic views with hidden-state and layer dropout. Training blends global, title and location similarities with larger field weight where title and location agree. Temperature falls from 0.085 to 0.04. This is our own simplified fusion and augmentation. It omits explicit hard-negative mining and does not reproduce the published UCL implementation.

## Reproduce locally

Use Python 3.12, torch 2.8.0+cpu, transformers 4.57.3 and numpy 2.5.5. Provide a local copy of [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) with tokenizer files and model.safetensors (SHA-256 53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db). Use a private working directory. The tensor files include a local text index and are evaluation outputs, not deployable checkpoints.

```sh
python train.py histories.json mini 41 42 43
python evaluate.py histories.json terms.json emb-41.pt emb-42.pt emb-43.pt
```

Each output row has four groups for k = 1, 3, 5, 10. Each group reports hits, pairs, extra hits and extra pairs over the classical union, hits and pairs after union with the top three full-text candidates, then hits guaranteed even under adverse tie-breaking, followed by wins and losses relative to frozen MiniLM. The full-text ranks are precomputed with ties via the replay SQL. Keep both input files from one consistent snapshot.

## References

[SC-Block paper](https://arxiv.org/abs/2303.03132) · [Author repository](https://github.com/wbsg-uni-mannheim/sc-block) · [UCL-Blocker paper](https://doi.org/10.1016/j.asoc.2026.114834)
