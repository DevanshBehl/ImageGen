"""Generation profiles and prompt construction."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    label: str
    settings: dict[str, int]
    # Measured on the M4 Pro (inference/BENCHMARK.md); used until this Mac has its own history.
    typical_seconds: int


PROFILES = {
    "fast": Profile("Fast", {"steps": 12, "resolution": 1024}, 250),
    "quality": Profile("Quality", {"steps": 25, "resolution": 1024}, 475),
    "detail": Profile("Detail", {"steps": 25, "resolution": 1536}, 1350),
}

# Worded so that the instruction always wins over the guidance.
PRESERVATION = {
    "off": "",
    "standard": "Keep everything that this instruction does not mention unchanged.",
    "strong": (
        "Keep everything that this instruction does not mention exactly unchanged, including the "
        "person's face, identity, expression, hair, hands, pose, body proportions and background."
    ),
}


REFERENCE = "The first image is the photo to edit. The second image is only a reference."


def build_prompt(instruction: str, preservation: str, has_reference: bool = False) -> str:
    parts = [instruction.strip(), REFERENCE if has_reference else "", PRESERVATION[preservation]]
    return "\n\n".join(p for p in parts if p)
