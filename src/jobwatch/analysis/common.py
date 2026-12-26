"""Canonical JSON artifacts: no pickle, network, or ambient state."""
from hashlib import sha256
import json


def pack(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('ascii')


def digest(value):
    return sha256(pack(value)).hexdigest()


def bytes_digest(value):
    return sha256(value).hexdigest()


class AnalysisError(ValueError):
    """Internal classification; never include source text in errors."""
