from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VEYRA_", env_file=ROOT / ".env")

    comfy_dir: Path
    comfy_python: Path
    workflow: Path = ROOT.parent / "inference/workflows/qwen_image_2_1_edit.json"
    data_dir: Path = Path.home() / "Library/Application Support/VEYRA"
    port: int = 8471
    web_dir: Path = ROOT.parent / "web/dist"
    max_upload_bytes: int = 40 * 1024**2
    max_pixels: int = 60_000_000
    min_free_disk_bytes: int = 2 * 1024**3
    keep_awake: bool = True
