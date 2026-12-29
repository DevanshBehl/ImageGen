"""Image files on disk. Paths come only from generated IDs, never from user input."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image as Pil
from PIL import ImageChops, ImageFilter, ImageOps

# Some phones write MPO, a JPEG with extra frames. Pillow opens it through its JPEG reader.
FORMATS = {"PNG": "png", "JPEG": "jpg", "MPO": "jpg", "WEBP": "webp"}
THUMB = 640
MIN_SIDE = 64


class InvalidImage(ValueError):
    """The message is safe to show to the user."""


@dataclass(frozen=True)
class Stored:
    format: str
    width: int
    height: int
    bytes: int


def _restore_outside(result: Pil.Image, source: Path, mask: Path) -> Pil.Image:
    with Pil.open(source) as original, Pil.open(mask) as painted:
        base = ImageOps.exif_transpose(original).convert("RGB")
        area = painted.convert("L")
        if base.size != result.size:
            base = base.resize(result.size, Pil.Resampling.LANCZOS)
            area = area.resize(result.size, Pil.Resampling.BILINEAR)
    # Fade only inwards from the edge, so no pixel outside the painted area is touched.
    area = area.point(lambda v: 255 if v >= 128 else 0)
    soft = area.filter(ImageFilter.GaussianBlur(max(2, max(result.size) / 250)))
    soft = ImageChops.darker(soft.point(lambda v: min(255, max(0, (v - 127) * 2))), area)
    return Pil.composite(result.convert("RGB"), base, soft)


class ImageStore:
    def __init__(self, root: Path, max_pixels: int):
        self.root = root
        self.incoming = root / "incoming"
        self.max_pixels = max_pixels
        self.incoming.mkdir(parents=True, exist_ok=True)
        for leftover in self.incoming.iterdir():
            leftover.unlink()

    def path(self, image_id: str, fmt: str) -> Path:
        return self.root / image_id[:2] / f"{image_id}.{fmt}"

    def thumb(self, image_id: str) -> Path:
        return self.root / image_id[:2] / f"{image_id}.thumb.webp"

    def add_upload(self, image_id: str, temp: Path) -> Stored:
        """Validate an upload and keep its bytes exactly as they were sent."""
        try:
            with Pil.open(temp, formats=("PNG", "JPEG", "WEBP")) as im:
                if im.width * im.height > self.max_pixels:
                    raise InvalidImage(
                        f"The image is larger than {self.max_pixels // 1_000_000} megapixels")
                if min(im.size) < MIN_SIDE:
                    raise InvalidImage(f"Each side must be at least {MIN_SIDE} pixels")
                fmt = FORMATS[im.format]
                im.load()
                upright = ImageOps.exif_transpose(im)
                return self._commit(image_id, fmt, upright, temp)
        except InvalidImage:
            raise
        except (OSError, SyntaxError, ValueError, Pil.DecompressionBombError) as exc:
            raise InvalidImage("This file is not a readable PNG, JPEG or WebP image") from exc

    def add_mask(self, mask_id: str, temp: Path, size: tuple[int, int]) -> None:
        """Store a painted mask at its source's size. White may change, black must not."""
        try:
            with Pil.open(temp, formats=("PNG",)) as im:
                if im.width * im.height > self.max_pixels:
                    raise InvalidImage("The mask is too large")
                if abs(im.width / im.height - size[0] / size[1]) > 0.02 * size[0] / size[1]:
                    raise InvalidImage("The mask does not match this image")
                mask = im.convert("L").resize(size, Pil.Resampling.BILINEAR)
        except InvalidImage:
            raise
        except (OSError, SyntaxError, ValueError, Pil.DecompressionBombError) as exc:
            raise InvalidImage("The mask is not a readable PNG image") from exc
        if mask.getextrema()[1] < 128:
            raise InvalidImage("The mask leaves nothing to change")
        target = self.path(mask_id, "png")
        target.parent.mkdir(exist_ok=True)
        mask.save(target, "PNG")

    def add_output(self, image_id: str, output: Path, source: Path | None = None,
                   mask: Path | None = None) -> Stored:
        """Keep a generated image without the prompt and workflow embedded in its metadata.

        With a mask, everything outside it is copied back from the source.
        """
        clean = self.incoming / f"{image_id}.png"
        with Pil.open(output) as im:
            im.load()
            im.info.clear()
            if source and mask:
                im = _restore_outside(im, source, mask)
            im.save(clean, "PNG")
            stored = self._commit(image_id, "png", im, clean)
        output.unlink()
        return stored

    def _commit(self, image_id: str, fmt: str, upright: Pil.Image, temp: Path) -> Stored:
        target = self.path(image_id, fmt)
        target.parent.mkdir(exist_ok=True)
        small = upright.convert("RGBA" if "A" in upright.getbands() else "RGB")
        small.thumbnail((THUMB, THUMB))
        small.save(self.thumb(image_id), "WEBP", quality=82)
        with temp.open("rb") as f:
            os.fsync(f.fileno())
        size = temp.stat().st_size
        os.replace(temp, target)
        return Stored(fmt, *upright.size, size)

    def delete(self, image_id: str, fmt: str) -> None:
        self.path(image_id, fmt).unlink(missing_ok=True)
        self.thumb(image_id).unlink(missing_ok=True)
