#!/usr/bin/env bash
# CPU mirror of docs/c5/dataset/gpu.sh at the pinned commit: identical steps,
# --device cpu, no CUDA assertion. Run from a new empty working directory.
# Usage: cpu-mirror.sh <code-dir> <python>
set -euo pipefail
code="$1"
py="$2"
"$py" -P -c 'import sys, torch, transformers; print(sys.version.split()[0], torch.__version__, transformers.__version__, "cpu")'
"$py" -P "$code/fetch_model.py"
"$py" -P "$code/benchmark.py" --arm audit
"$py" -P -m unittest discover -s "$code" -p 'test_dataset.py'
"$py" -P "$code/benchmark.py" --device cpu --arm frozen --out run-frozen
for arm in sc hard dropout; do
    for seed in 41 42 43; do
        "$py" -P "$code/benchmark.py" --device cpu --steps 32 --arm "$arm" --seed "$seed" --out "run-$arm-$seed"
    done
done
"$py" -P - <<'PY'
from pathlib import Path
import json,statistics
runs = [json.loads(p.read_text()) for p in Path('.').glob('run-*/metrics.json')]
assert len(runs)==10
for arm in ('frozen','sc','hard','dropout'):
    group=[r for r in runs if r['arm']==arm]
    for k in ('1','3','5','10','50'):
        rates=[r['hits'][k]/r['test_queries'] for r in group]
        print(arm,k,statistics.mean(rates),min(rates),max(rates))
PY
