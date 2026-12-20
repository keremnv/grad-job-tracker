#!/usr/bin/env bash
# C5 system comparison: learning curves, random-candidates control and a second
# encoder on one SageMaker GPU training instance.
# Public code and data only. Everything is written to /opt/ml/model, which
# SageMaker uploads to the private experiment bucket at the end. Always exits 0
# so partial results are uploaded; per-step outcomes are in status.txt.
set -uo pipefail
IN=${C5_IN:-/opt/ml/input/data/code}
OUT=${C5_OUT:-/opt/ml/model}
B=${C5_BUNDLE:-/opt/c5}
V=${C5_VENV:-/opt/c5venv}
mkdir -p "$OUT"

note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$OUT/status.txt"; }

suite() {  # name code-dir extra-sampler(yes|no)
    local name=$1 code=$2 sampler=$3 W="$OUT/$1" pid="" t0 t1 rc
    mkdir -p "$W"
    cd "$W" || return
    if [[ $sampler == yes ]]; then
        nvidia-smi --query-gpu=timestamp,memory.used,memory.total,utilization.gpu \
            --format=csv -lms 250 > gpu-samples.csv &
        pid=$!
    fi
    t0=$(date +%s.%N)
    PYTHONPATH="$B/probe${PYTHONPATH:+:$PYTHONPATH}" C5_PROBE_LOG="$W/probe.jsonl" bash "$code/gpu.sh" > summary.log 2>&1
    rc=$?
    t1=$(date +%s.%N)
    [[ -n $pid ]] && kill "$pid" 2>/dev/null
    note "$name gpu.sh exit=$rc wall_seconds=$(python -c "print(round($t1-$t0,1))")"
}

repeat() {  # name code-dir source-suite
    local name=$1 code=$2 src="$OUT/$3" W="$OUT/$1" rc
    mkdir -p "$W"
    cd "$W" || return
    for spec in "frozen 41" "sc 41" "hard 41"; do
        set -- $spec
        PYTHONPATH="$B/probe${PYTHONPATH:+:$PYTHONPATH}" C5_PROBE_LOG="$W/probe.jsonl" python "$code/benchmark.py" \
            --device cuda --arm "$1" --seed "$2" --steps 32 \
            --archive "$src/wdc.zip" --model "$src/mini" --out "run-$1-$2" >> repeat.log 2>&1
        rc=$?
        note "$name $1-$2 exit=$rc"
    done
}

main() {
    note start
    mkdir -p "$B" && tar -xzf "$IN/bundle.tar.gz" -C "$B" || { note "bundle extract FAILED"; return; }
    (cd "$B" && sha256sum -c --quiet SHA256SUMS) || { note "bundle checksum FAILED"; return; }
    note "bundle verified"

    E="$OUT/environment"; mkdir -p "$E"
    nvidia-smi > "$E/nvidia-smi.txt" 2>&1
    nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv > "$E/gpu.csv" 2>&1
    (lscpu || cat /proc/cpuinfo) > "$E/cpu.txt" 2>&1
    free -m > "$E/memory.txt" 2>&1
    locale > "$E/locale.txt" 2>&1
    uname -srm > "$E/uname.txt"; cat /etc/os-release > "$E/os-release.txt" 2>&1
    command -v python > "$E/system-python.txt"; python -V >> "$E/system-python.txt" 2>&1
    python -m pip freeze > "$E/system-pip-freeze.txt" 2>&1
    python -c "import importlib.util as u; s=u.find_spec('sitecustomize'); print(s.origin if s else None)" > "$E/system-sitecustomize.txt" 2>&1
    printf 'PYTHONPATH=%s\n' "${PYTHONPATH:-}" >> "$E/system-sitecustomize.txt"

    torch_site=$(python -c 'import os, torch; print(os.path.dirname(os.path.dirname(torch.__file__)))') \
        || { note "system torch import FAILED"; return; }
    python -m venv --system-site-packages "$V" || { note "venv FAILED"; return; }
    if ! "$V/bin/python" -c 'import torch' 2>/dev/null; then
        # Interpreter was itself a venv: expose the system CUDA PyTorch explicitly.
        echo "$torch_site" > "$("$V/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')/c5-system-torch.pth"
        note "venv: added system torch path via .pth"
    fi
    "$V/bin/python" -c 'import torch' || { note "venv cannot import system torch"; return; }
    "$V/bin/python" -m pip install --no-cache-dir --disable-pip-version-check \
        'transformers==4.57.3' 'tokenizers==0.22.2' 'safetensors==0.8.0' 'huggingface-hub==0.36.2' \
        > "$E/pip-install.txt" 2>&1 || { note "pip install FAILED"; return; }
    export PATH="$V/bin:$PATH"
    python -m pip freeze --local > "$E/venv-local-freeze.txt" 2>&1
    python -m pip freeze > "$E/venv-visible-freeze.txt" 2>&1
    python - > "$E/versions.json" 2>&1 <<'PY'
import json, os, platform, sys
import huggingface_hub, numpy, safetensors, tokenizers, torch, transformers
keys = ("TORCH_ALLOW_TF32_CUBLAS_OVERRIDE", "NVIDIA_TF32_OVERRIDE", "CUBLAS_WORKSPACE_CONFIG",
        "LANG", "LC_ALL", "PYTHONHASHSEED", "OMP_NUM_THREADS")
print(json.dumps(dict(
    python=platform.python_version(), executable=sys.executable,
    torch=torch.__version__, torch_path=os.path.dirname(torch.__file__),
    cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version(),
    transformers=transformers.__version__, tokenizers=tokenizers.__version__,
    safetensors=safetensors.__version__, huggingface_hub=huggingface_hub.__version__,
    numpy=numpy.__version__, cuda_available=torch.cuda.is_available(),
    gpu=torch.cuda.get_device_name(0), gpu_total_bytes=torch.cuda.get_device_properties(0).total_memory,
    capability=torch.cuda.get_device_capability(0),
    default_matmul_allow_tf32=torch.backends.cuda.matmul.allow_tf32,
    default_cudnn_allow_tf32=torch.backends.cudnn.allow_tf32,
    default_float32_matmul_precision=torch.get_float32_matmul_precision(),
    preferred_encoding=__import__("locale").getpreferredencoding(False),
    env={k: os.environ.get(k) for k in keys},
), indent=1))
PY
    note "environment recorded: $(python -c 'import torch,transformers,sys;print(sys.version.split()[0],torch.__version__,transformers.__version__,torch.cuda.get_device_name(0))' 2>&1)"


    S="$B/c5/compare"
    python - "$B/manifests" "$OUT/models" > "$E/model-fetch.txt" 2>&1 <<'PY2'
import hashlib, json, sys
from pathlib import Path
from huggingface_hub import snapshot_download
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
for m in sorted(src.glob("*.json")):
    info = json.loads(m.read_text())
    target = dst / info["name"]
    snapshot_download(info["repo"], revision=info["revision"], allow_patterns=list(info["files"]),
                      local_dir=target, token=False)
    for rel, digest in info["files"].items():
        got = hashlib.sha256((target / rel).read_bytes()).hexdigest()
        assert got == digest, (info["name"], rel)
    print(info["name"], info["revision"], "verified", len(info["files"]), "files")
PY2
    rc=$?; note "models fetch exit=$rc"; [[ $rc == 0 ]] || return

    nvidia-smi --query-gpu=timestamp,memory.used,memory.total,utilization.gpu --format=csv -lms 500 > "$OUT/gpu-samples.csv" &
    sampler=$!
    curve() {  # label model-name pooling seeds...
        local label=$1 name=$2 pooling=$3; shift 3
        local W="$OUT/runs/$name" t0 rc
        mkdir -p "$W"; t0=$(date +%s)
        python "$S/train.py" "$B/wdc.zip" "$W" --model "$OUT/models/$name" --name "$name" --pooling "$pooling" \
            --arms frozen sc hard sc_rand dropout --seeds "$@" --checkpoints 32 64 128 256 512 --save-at 32 \
            --device cuda >> "$W/train.log" 2>&1
        rc=$?
        rm -rf "$W"/encoder-*
        note "$label exit=$rc seconds=$(( $(date +%s) - t0 ))"
    }
    curve "minilm seeds 41-43" minilm-l6 mean 41 42 43
    curve "bge-small seeds 41-43" bge-small cls 41 42 43
    curve "minilm seeds 44-45" minilm-l6 mean 44 45
    kill "$sampler" 2>/dev/null
    rm -rf "$OUT/models"
    note done
}

main 2>&1 | tee -a "$OUT/job.log"
exit 0
