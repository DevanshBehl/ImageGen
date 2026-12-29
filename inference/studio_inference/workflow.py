"""An API-format ComfyUI workflow plus the named inputs the app may set.

File format:
  {"nodes": {<ComfyUI API-format graph>},
   "bindings": {"prompt": ["6", "text"], "seed": ["3", "seed"], "image": ["10", "image"]},
   "output": "9",
   "references": ["10", "images.image_"]}     (optional; references are numbered from 2)
"""
from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .engine import EngineError


@dataclass(frozen=True)
class Workflow:
    nodes: dict[str, dict]
    bindings: dict[str, tuple[str, str]]
    output: str
    references: tuple[str, str] | None = None

    @classmethod
    def from_file(cls, path: Path) -> Workflow:
        data = json.loads(path.read_text())
        wf = cls(data["nodes"], {k: tuple(v) for k, v in data["bindings"].items()}, data["output"],
                 tuple(data["references"]) if "references" in data else None)
        for name in ("prompt", "seed"):
            if name not in wf.bindings:
                raise EngineError(f"Workflow has no '{name}' binding")
        for name, (node, field) in wf.bindings.items():
            if field not in wf.nodes.get(node, {}).get("inputs", {}):
                raise EngineError(f"Binding '{name}' points to missing input {node}.{field}")
        if wf.output not in wf.nodes:
            raise EngineError(f"Output node {wf.output} does not exist")
        return wf

    def render(self, values: dict[str, object], references: Sequence[str] = ()) -> dict[str, dict]:
        unknown = values.keys() - self.bindings.keys()
        if unknown:
            raise EngineError(f"Workflow does not support: {', '.join(sorted(unknown))}")
        if "image" in self.bindings and "image" not in values:
            raise EngineError("This workflow needs a source image")
        if references and not self.references:
            raise EngineError("This workflow does not support reference images")
        nodes = copy.deepcopy(self.nodes)
        for number, name in enumerate(references, start=2):
            node, prefix = self.references
            nodes[f"reference_{number}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
            nodes[node]["inputs"][f"{prefix}{number}"] = [f"reference_{number}", 0]
        for name, value in values.items():
            node, field = self.bindings[name]
            nodes[node]["inputs"][field] = value
        return nodes

    def problems(self, object_info: dict[str, dict]) -> list[str]:
        """Compare with a live install: missing node types and unavailable model files."""
        found = []
        bound = set(self.bindings.values())
        for node_id, node in self.nodes.items():
            kind = node["class_type"]
            if kind not in object_info:
                found.append(f"Node type '{kind}' is not installed")
                continue
            spec = object_info[kind].get("input", {})
            fields = {**spec.get("required", {}), **spec.get("optional", {})}
            for field, value in node["inputs"].items():
                if (node_id, field) in bound or not isinstance(value, str):
                    continue
                choices = _choices(fields.get(field))
                if choices is not None and value not in choices:
                    found.append(f"{kind}.{field}: '{value}' is not available")
        return found


def _choices(spec: list | None) -> list | None:
    if not spec:
        return None
    if isinstance(spec[0], list):
        return spec[0]
    if spec[0] == "COMBO" and len(spec) > 1:
        return spec[1].get("options")
    return None
