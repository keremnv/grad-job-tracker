"""Embed short texts with the already-local MiniLM on CPU. Reads a JSON list of strings, writes a float16 matrix. Never downloads.

A shard (`3/6`) embeds part of the list, so shards can run side by side; `join` puts them together.
"""
import argparse
import json
import os
import sys
import time

import numpy as np


def join(parts, target):
    pieces = [np.load(p) for p in parts]
    out = np.zeros((sum(map(len, pieces)), pieces[0].shape[1]), 'float16')
    for i, x in enumerate(pieces):
        out[i::len(pieces)] = x
    np.save(target, out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--model', required=True)
    p.add_argument('--texts', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--tokens', type=int, default=64)
    p.add_argument('--threads', type=int, default=4)
    p.add_argument('--shard', default='1/1')
    p.add_argument('--limit', type=int, help='Only time this many texts; writes nothing')
    a = p.parse_args()
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false')
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.set_num_threads(a.threads)
    k, n = map(int, a.shard.split('/'))
    with open(a.texts) as f:
        texts = json.load(f)[k - 1::n][:a.limit]
    tok, net = AutoTokenizer.from_pretrained(a.model), AutoModel.from_pretrained(a.model).eval()
    unique = sorted(set(texts), key=lambda t: (len(t), t))
    at, out, start = {t: i for i, t in enumerate(unique)}, np.zeros((len(unique), net.config.hidden_size), 'float16'), time.time()
    with torch.inference_mode():
        for i in range(0, len(unique), 256):
            batch = tok(unique[i:i + 256], padding=True, truncation=True, max_length=a.tokens, return_tensors='pt')
            hidden, mask = net(**batch).last_hidden_state, batch['attention_mask'].unsqueeze(-1)
            out[i:i + 256] = torch.nn.functional.normalize((hidden * mask).sum(1) / mask.sum(1), dim=1).numpy()
            if i // 256 % 40 == 0:
                print(f'{min(i + 256, len(unique))}/{len(unique)} {time.time() - start:.0f}s', file=sys.stderr, flush=True)
    if not a.limit:
        np.save(a.out, out[[at[t] for t in texts]])
    print(json.dumps({'texts': len(texts), 'unique': len(unique), 'seconds': round(time.time() - start, 1), 'threads': a.threads}))


if __name__ == '__main__':
    main()
