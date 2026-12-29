"""Read-only audit of a ComfyUI install and its model files.

  uv run python -m studio_inference.audit --comfy DIR --python PY [--models DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import subprocess
from collections import Counter
from pathlib import Path

from . import memory

EXPECTED = (
    "qwen_image_2.1_int8_convrot.safetensors",
    "qwen3vl_8b_int8_convrot.safetensors",
    "qwen_image_2.1_vae_bf16.safetensors",
)
PROBE = """
import json, platform, torch
print(json.dumps({"python": platform.python_version(), "torch": torch.__version__,
  "mps_available": torch.backends.mps.is_available()}))
"""


def inspect_safetensors(path: Path) -> dict[str, object]:
    """Read the header only, and check that the file is complete."""
    size = path.stat().st_size
    with path.open("rb") as f:
        prefix = f.read(8)
        length = struct.unpack("<Q", prefix)[0] if len(prefix) == 8 else size
        if length > size - 8:
            return {"path": str(path), "gib": round(size / memory.GIB, 2), "complete": False}
        header = json.loads(f.read(length))
    header.pop("__metadata__", None)
    params: Counter[str] = Counter()
    for t in header.values():
        params[t["dtype"]] += math.prod(t["shape"])
    end = max((t["data_offsets"][1] for t in header.values()), default=0)
    return {
        "path": str(path),
        "gib": round(size / memory.GIB, 2),
        "complete": size == 8 + length + end,
        "tensors": len(header),
        "params_by_dtype": dict(params),
        "quantized_layers": sum(k.endswith("comfy_quant") for k in header),
    }


def audit(comfy: Path, python: Path, models: Path) -> dict[str, object]:
    version = comfy / "comfyui_version.py"
    probe = subprocess.run([str(python), "-c", PROBE], capture_output=True, text=True, timeout=120)
    custom = comfy / "custom_nodes"
    return {
        "comfyui_version": version.read_text().split('"')[1] if version.exists() else None,
        "runtime": json.loads(probe.stdout) if probe.returncode == 0 else {"error": probe.stderr},
        "custom_nodes": sorted(p.name for p in custom.iterdir()
                               if p.is_dir() and not p.name.startswith(("_", ".")))
        if custom.exists() else [],
        "models": {name: [inspect_safetensors(p) for p in sorted(models.rglob(name))]
                   for name in EXPECTED},
        "memory": memory.snapshot().as_dict(),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--comfy", type=Path, required=True)
    p.add_argument("--python", type=Path, required=True, help="the interpreter ComfyUI uses")
    p.add_argument("--models", type=Path, help="default: COMFY/models")
    a = p.parse_args()
    print(json.dumps(audit(a.comfy, a.python, a.models or a.comfy / "models"), indent=2))


if __name__ == "__main__":
    main()
