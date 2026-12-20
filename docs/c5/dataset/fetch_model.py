"""Download only the six pinned public files and verify their content."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

# Immutable Hugging Face commit whose six files match model.sha256 (checked
# 20 December 2026); the digests still decide acceptance.
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
target = Path("mini")
target.mkdir(exist_ok=True)
for line in Path(__file__).with_name("model.sha256").read_text().splitlines():
    digest, name = line.split()
    dest = target / name
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
        continue
    with urlopen(
        "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/"
        + REVISION
        + "/"
        + name,
        timeout=120,
    ) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError(f"Unexpected content: {name}")
    dest.write_bytes(content)
