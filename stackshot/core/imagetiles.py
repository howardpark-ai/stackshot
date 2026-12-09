"""imagetiles.py: how a photo or screenshot is cut into pieces a model reads at native pixels. The one place of the rule that `get_file` (web/tools/files.py) and the client's `file` verb (fleet/client.py) share: the limits of what the model
reads without shrinking an image (EDGE_MAX pixels on the long edge, TOKENS_MAX visual tokens, a token being one 28 x 28 pixel cell: ceil(w/28) * ceil(h/28)), the fewest tiles that cover an image with OVERLAP between neighbours and each tile inside those limits,
the region form "x,y,w,h", and the open, flatten, crop and JPEG steps. Only the standard library is imported at the top, so the client (which imports nothing else at start) can import this module; Pillow is imported inside the functions that need it."""
from __future__ import annotations

import io
import warnings
from typing import Any

EDGE_MAX = 2576              # pixels of the long edge of an image the model reads without shrinking it
TOKENS_MAX = 4784            # visual tokens (ceil(w/28) * ceil(h/28)) of an image the model reads without shrinking it
TILES_MAX = 12               # tiles of one image; an image that needs more is answered with the overview and the way to ask for a region
OVERLAP = 0.06               # share of a tile that its neighbour repeats, so text cut at an edge is whole in one of them
PIXELS_MAX = 100_000_000     # pixels of an image that is opened at all (a file small on disk can be a bomb in memory)
QUALITY = (85, 75, 65, 55)   # JPEG qualities tried in turn until a copy fits its byte cap (85 is what every copy that fits at all gets)
ID_ECHO = 64                 # characters of a refused value that the refusal repeats

FORM = 'region is "x,y,w,h": four whole numbers, in pixels of the original image after its EXIF orientation (x,y the top-left corner), e.g. "100,200,800,600"'


class ImageError(Exception):
    """An image that is not opened: the message is the reason; `bomb` when it has too many pixels to be opened."""

    def __init__(self, why: str, bomb: bool = False) -> None:
        super().__init__(why)
        self.bomb = bomb


class RegionError(ValueError):
    """A region that is not the form or lies outside the image: the message is one line naming the form and the image's size."""


def sniff(head: bytes) -> str:
    """The image type of a file's first bytes: image/png, image/jpeg, image/gif or image/webp; "" for anything else (SVG included: it can carry a script, so it is a download like any other file)."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return ""


def tokens(w: int, h: int) -> int:
    """The visual tokens the model reads an image of w x h pixels as: one per 28 x 28 cell."""
    return -(-w // 28) * -(-h // 28)


def fits(w: int, h: int) -> bool:
    """Whether the model reads an image of this size without shrinking it itself."""
    return max(w, h) <= EDGE_MAX and tokens(w, h) <= TOKENS_MAX


def fit_size(w: int, h: int) -> tuple[int, int]:
    """The largest size of the same shape that fits EDGE_MAX and TOKENS_MAX (the size itself when it fits)."""
    if fits(w, h):
        return w, h
    long = max(w, h)
    est = int(long * (TOKENS_MAX * 784 / (w * h)) ** 0.5) + 28            # where the token cap bites, then walked down to the exact size
    for edge in range(min(long, EDGE_MAX, est), 0, -1):
        nw, nh = max(1, round(w * edge / long)), max(1, round(h * edge / long))
        if fits(nw, nh):
            return nw, nh
    return 1, 1


def _span(total: int, n: int) -> int:
    """The length of each of n tiles along a side of `total` pixels so that neighbours share at least OVERLAP of a tile."""
    if n == 1:
        return total
    pct = round(OVERLAP * 100)
    return min(total, -(-total * 100 // (100 * n - pct * (n - 1))))


def _starts(total: int, tile: int, n: int) -> list[int]:
    """Where the n tiles of length `tile` start along a side: evenly, the first at 0, the last ending at `total`."""
    if n == 1:
        return [0]
    return [(2 * i * (total - tile) + (n - 1)) // (2 * (n - 1)) for i in range(n)]


def grid(w: int, h: int) -> list[tuple[int, int, int, int]] | None:
    """The boxes (x, y, w, h) of the fewest tiles that cover a w x h image, each fitting the model's limits, row by row; None when that takes more than TILES_MAX."""
    best: tuple[tuple[int, int], int, int, int, int] | None = None
    for c in range(1, TILES_MAX + 1):
        for r in range(1, TILES_MAX // c + 1):
            tw, th = _span(w, c), _span(h, r)
            if not fits(tw, th):
                continue
            key = (c * r, tokens(tw, th))
            if best is None or key < best[0]:
                best = (key, c, r, tw, th)
    if best is None:
        return None
    _, c, r, tw, th = best
    return [(x, y, tw, th) for y in _starts(h, th, r) for x in _starts(w, tw, c)]


def clamp(raw: str, w: int, h: int) -> tuple[tuple[int, int, int, int], str]:
    """((x, y, w, h) of a region inside a w x h image, a note when it was cut to fit). RegionError with one line when the region is not that form or lies outside."""
    def bad(why: str) -> RegionError:
        return RegionError(f"bad region {raw[:ID_ECHO]!r}: {why}. {FORM}. The image is {w} x {h} px.")
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 4:
        raise bad(f"{len(parts)} values, not 4")
    try:
        x, y, rw, rh = (int(p) for p in parts)
    except ValueError:
        raise bad("only whole numbers are allowed") from None
    if x < 0 or y < 0:
        raise bad("x and y cannot be negative")
    if rw <= 0 or rh <= 0:
        raise bad("w and h must be positive")
    if x >= w or y >= h:
        raise bad("the corner is outside the image")
    cw, ch = min(rw, w - x), min(rh, h - y)
    note = f" (clamped to the image: you asked {x},{y},{rw},{rh})" if (cw, ch) != (rw, rh) else ""
    return (x, y, cw, ch), note


def open_upright(data: bytes) -> Any:
    """The image of these bytes, loaded and upright by its EXIF orientation (a GIF gives its first frame). ImageError when Pillow cannot read it (corrupt, truncated, no decoder) or it has over PIXELS_MAX pixels."""
    from PIL import Image as PILImage, ImageOps
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PILImage.DecompressionBombWarning)
            im = PILImage.open(io.BytesIO(data))
            if im.width * im.height > PIXELS_MAX:
                raise ImageError(f"it has {im.width * im.height:,} pixels, over the {PIXELS_MAX:,} that are opened", bomb=True)
            im = ImageOps.exif_transpose(im)
            im.load()
            return im
    except ImageError:
        raise
    except PILImage.DecompressionBombError:
        raise ImageError(f"it has more than {PIXELS_MAX:,} pixels", bomb=True) from None
    except Exception:                                             # corrupt, truncated, no decoder (HEIC), unsupported: never an exception to the caller
        raise ImageError("it could not be read as an image") from None


def to_rgb(im: Any) -> Any:
    """The image as RGB, an image with transparency on white."""
    from PIL import Image as PILImage
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        white = PILImage.new("RGB", im.size, (255, 255, 255))
        white.paste(im, mask=im.getchannel("A"))
        return white
    return im if im.mode == "RGB" else im.convert("RGB")


def shrink(im: Any, size: tuple[int, int]) -> Any:
    """The image at `size` (itself when it is that size)."""
    from PIL import Image as PILImage
    return im if im.size == size else im.resize(size, PILImage.Resampling.LANCZOS)


def crop(im: Any, box: tuple[int, int, int, int]) -> Any:
    return im.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))


def jpeg(im: Any, quality: int) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def encode(im: Any, cap: int) -> tuple[bytes, Any, int]:
    """(JPEG bytes, the image as encoded, the quality) of `im` at the best of QUALITY that fits `cap` bytes, else smaller (noise: smaller, not worse)."""
    from PIL import Image as PILImage
    out, q = b"", QUALITY[0]
    for q in QUALITY:
        out = jpeg(im, q)
        if len(out) <= cap:
            return out, im, q
    while len(out) > cap and max(im.size) > 64:
        im = im.resize((max(1, im.width * 4 // 5), max(1, im.height * 4 // 5)), PILImage.Resampling.LANCZOS)
        out = jpeg(im, q)
    return out, im, q
