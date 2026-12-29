#!/usr/bin/env bash
# On an already provisioned GPU worker, in a new private working directory.
set -euo pipefail
code="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python -c 'import torch, transformers; assert torch.cuda.is_available(), "CUDA unavailable"; print(torch.__version__,transformers.__version__,torch.cuda.get_device_name(0))'
python "$code/fetch_model.py"
python "$code/benchmark.py" --arm audit
python -m unittest discover -s "$code" -p 'test_dataset.py'
python "$code/benchmark.py" --device cuda --arm frozen --out run-frozen
for arm in sc hard dropout; do
    for seed in 41 42 43; do
        python "$code/benchmark.py" --device cuda --steps 32 --arm "$arm" --seed "$seed" --out "run-$arm-$seed"
    done
done
python - <<'PY'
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
