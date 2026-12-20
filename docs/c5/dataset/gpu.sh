#!/usr/bin/env bash
# On an already provisioned GPU worker, in a new private working directory.
set -euo pipefail
code="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python - <<'PY'
import sys, torch, transformers
assert torch.cuda.is_available(), "CUDA unavailable"
assert sys.version_info[:2] == (3, 12), f"Python 3.12 required, found {sys.version}"
assert transformers.__version__ == "4.57.3", f"transformers 4.57.3 required, found {transformers.__version__}"
print(sys.version.split()[0], torch.__version__, transformers.__version__, torch.version.cuda, torch.cuda.get_device_name(0))
PY
{
    git -C "$code" rev-parse HEAD 2>/dev/null || echo "commit unknown"
    python -m pip freeze
    nvidia-smi
} > environment.txt 2>&1 || true
if command -v nvidia-smi >/dev/null; then
    nvidia-smi --query-gpu=timestamp,memory.used,memory.total,utilization.gpu \
        --format=csv -lms 250 > gpu-samples.csv &
    sampler=$!
    trap 'kill "$sampler" 2>/dev/null || true' EXIT
fi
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
runs = [json.loads(p.read_text()) for p in sorted(Path('.').glob('run-*/metrics.json'))]
assert len(runs)==10
for arm in ('frozen','sc','hard','dropout'):
    group=sorted((r for r in runs if r['arm']==arm), key=lambda r: r['seed'])
    for k in ('1','3','5','10','50'):
        rates=[r['hits'][k]/r['test_queries'] for r in group]
        print(arm,k,statistics.mean(rates),min(rates),max(rates))
for arm in ('frozen','sc','hard','dropout'):
    group=sorted((r for r in runs if r['arm']==arm), key=lambda r: r['seed'])
    for k in ('1','3','5','10','50'):
        hits=[r['hits'][k] for r in group]
        sd=statistics.stdev(hits) if len(hits)>1 else 0.0
        print('hits',arm,k,hits,'mean',round(statistics.mean(hits),2),'sd',round(sd,2))
sc={r['seed']:r for r in runs if r['arm']=='sc'}
for r in sorted((r for r in runs if r['arm']=='hard'), key=lambda r: r['seed']):
    print('hard-minus-sc seed',r['seed'],{k:r['hits'][k]-sc[r['seed']]['hits'][k] for k in r['hits']})
for r in sorted(runs, key=lambda r: (r['arm'], r['seed'])):
    print('cost',r['arm'],r['seed'],r.get('timing'),r.get('peak_gpu_memory'))
PY
