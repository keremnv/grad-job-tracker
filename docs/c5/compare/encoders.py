"""Local transformer encoders: pinned download, pooling and scoring.

Encoding mirrors ../dataset/benchmark.py: batches of 64 in input order,
padding to the longest item, truncation at max_length, pooling, L2
normalisation, float32 cosine scores rounded to six decimals.
"""

import json
from pathlib import Path

from common import sha256

# Open encoders compared frozen. Revision None resolves "main" once and records
# the commit; pooling follows each model's 1_Pooling/config.json.
MODELS = {
    "minilm-l6": dict(repo="sentence-transformers/all-MiniLM-L6-v2"),
    "minilm-l12": dict(repo="sentence-transformers/all-MiniLM-L12-v2"),
    "mpnet-base": dict(repo="sentence-transformers/all-mpnet-base-v2"),
    "bge-small": dict(repo="BAAI/bge-small-en-v1.5"),
    "bge-base": dict(repo="BAAI/bge-base-en-v1.5"),
    "e5-small": dict(repo="intfloat/e5-small-v2", prefix="query: "),
    "gte-small": dict(repo="thenlper/gte-small"),
}
PATTERNS = [
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "vocab.txt",
    "1_Pooling/config.json",
    "modules.json",
    "sentence_bert_config.json",
]


def fetch(name, root):
    """Download safetensors weights and tokenizer at a pinned commit."""
    from huggingface_hub import HfApi, snapshot_download

    spec = MODELS[name]
    target = Path(root) / name
    manifest = target / "manifest.json"
    if manifest.exists():
        return json.loads(manifest.read_text())
    sha = (
        HfApi().model_info(spec["repo"], revision=spec.get("revision"), token=False).sha
    )
    snapshot_download(
        spec["repo"],
        revision=sha,
        allow_patterns=PATTERNS,
        local_dir=target,
        token=False,
    )
    if not (target / "model.safetensors").exists():
        raise FileNotFoundError(f"{name}: no safetensors weights at {sha}")
    pool = target / "1_Pooling" / "config.json"
    cfg = json.loads(pool.read_text()) if pool.exists() else {}
    pooling = "cls" if cfg.get("pooling_mode_cls_token") else "mean"
    files = {
        str(p.relative_to(target)): sha256(p)
        for p in sorted(target.rglob("*"))
        if p.is_file() and ".cache" not in p.parts
    }
    info = dict(
        name=name,
        repo=spec["repo"],
        revision=sha,
        pooling=pooling,
        prefix=spec.get("prefix", ""),
        files=files,
    )
    manifest.write_text(json.dumps(info, indent=1))
    return info


class Encoder:
    def __init__(self, path, pooling="mean", max_length=48, prefix="", device="cpu"):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).to(device)
        self.pooling, self.max_length, self.prefix = pooling, max_length, prefix
        self.device = device

    def __call__(self, text):
        from torch.nn import functional as F

        batch = self.tok(
            [self.prefix + t for t in text],
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        ).to(self.device)
        z = self.model(**batch).last_hidden_state
        if self.pooling == "cls":
            v = z[:, 0]
        else:
            w = batch.attention_mask[..., None]
            v = (z * w).sum(1) / w.sum(1)
        return F.normalize(v, dim=-1)

    def many(self, text):
        torch = self.torch
        with torch.no_grad():
            self.model.eval()
            return torch.cat([self(text[i : i + 64]) for i in range(0, len(text), 64)])


def scores(x, y):
    s = (x @ y.T).round(decimals=6)
    if not s.isfinite().all():
        raise ValueError("nonfinite scores")
    return s.cpu().numpy()
