"""Download only the six pinned public files and verify their content."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

target = Path("mini")
target.mkdir(exist_ok=True)
for line in Path(__file__).with_name("model.sha256").read_text().splitlines():
    digest, name = line.split()
    dest = target / name
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
        continue
    with urlopen(
        "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/"
        + name,
        timeout=120,
    ) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError(f"Unexpected content: {name}")
    dest.write_bytes(content)
