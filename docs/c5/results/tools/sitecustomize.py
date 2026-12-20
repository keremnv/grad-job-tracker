"""Measurement-only hook for the C5 public benchmark.

Active only when C5_PROBE_LOG is set and the process runs benchmark.py. It
records phase timestamps and CUDA allocator peaks, appending one JSON line per
process. It never changes seeds, data, model inputs or numerical settings.

Phase boundaries, taken after torch.cuda.synchronize() on CUDA:
  train_start  AdamW constructed (trained arms only; after model load and .train())
  train_end    entry to PreTrainedModel.save_pretrained (after the last optim.step)
  save_end     exit from the tokenizer save_pretrained
  eval_start   last nn.Module.eval() call (evaluate() starts with model.eval())
  end          interpreter exit, after metrics.json is written
"""

import atexit
import json
import os
import sys
import time

_LOG = os.environ.get("C5_PROBE_LOG")
_ARGV = list(getattr(sys, "orig_argv", sys.argv))

if _LOG and any(a.endswith("benchmark.py") for a in _ARGV):
    _p0 = time.perf_counter()
    _wall0 = time.time()
    _marks = {}
    _evals = []
    _mem = {}

    def _cuda():
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available() and torch.cuda.is_initialized():
            return torch
        return None

    def _now():
        torch = _cuda()
        if torch is not None:
            torch.cuda.synchronize()
        return time.perf_counter() - _p0

    def _install():
        import torch
        import transformers.modeling_utils as mu
        import transformers.tokenization_utils_base as tb

        adamw_init = torch.optim.AdamW.__init__

        def adamw(self, *a, **k):
            _marks.setdefault("train_start", _now())
            return adamw_init(self, *a, **k)

        torch.optim.AdamW.__init__ = adamw

        model_save = mu.PreTrainedModel.save_pretrained

        def save_model(self, *a, **k):
            _marks.setdefault("train_end", _now())
            t = _cuda()
            if t is not None:
                _mem["train_peak_allocated"] = t.cuda.max_memory_allocated()
                _mem["train_peak_reserved"] = t.cuda.max_memory_reserved()
                t.cuda.reset_peak_memory_stats()
            return model_save(self, *a, **k)

        mu.PreTrainedModel.save_pretrained = save_model

        tok_save = tb.PreTrainedTokenizerBase.save_pretrained

        def save_tok(self, *a, **k):
            out = tok_save(self, *a, **k)
            _marks["save_end"] = _now()
            return out

        tb.PreTrainedTokenizerBase.save_pretrained = save_tok

        # transformers' PreTrainedModel overrides eval() with train(False), so
        # hook that method; evaluate() in benchmark.py begins with model.eval().
        model_eval = mu.PreTrainedModel.eval

        def ev(self):
            _evals.append(_now())
            return model_eval(self)

        mu.PreTrainedModel.eval = ev

    try:
        _install()
    except Exception as exc:  # measurement must never break the benchmark
        _marks["install_error"] = repr(exc)

    @atexit.register
    def _write():
        rec = {"argv": _ARGV[1:], "wall_start": _wall0, "pid": os.getpid()}
        rec["end"] = _now()
        if _evals:
            rec["eval_start"] = _evals[-1]
        rec.update(_marks)
        torch = _cuda()
        if torch is not None:
            dev = torch.cuda.current_device()
            props = torch.cuda.get_device_properties(dev)
            rec.update(
                gpu=props.name,
                gpu_total_bytes=props.total_memory,
                peak_allocated=torch.cuda.max_memory_allocated(),
                peak_reserved=torch.cuda.max_memory_reserved(),
                **_mem,
            )
            if "train_peak_allocated" in _mem:
                rec["eval_peak_allocated"] = rec.pop("peak_allocated")
                rec["eval_peak_reserved"] = rec.pop("peak_reserved")
        if "train_start" in rec and "train_end" in rec:
            rec["train_seconds"] = rec["train_end"] - rec["train_start"]
        if "eval_start" in rec:
            rec["eval_seconds"] = rec["end"] - rec["eval_start"]
        with open(_LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")
