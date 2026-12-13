"""Azahar custom-texture lookup hashes and dump filenames.

Azahar (commit 8a4f2cbe3ff5427423d06b411dc344b1b1dda317) hashes a surface
in `RasterizerCache::ComputeHash`:

  * use_new_hash false (legacy): CityHash64 of the buffer produced by
    DecodeTexture(..., convert=false). That buffer is linear and
    bottom-up (OpenGL origin). Color formats stay in native GPU byte
    order. Texture formats (IA8, RG8, I8, A8, IA4, I4, A4, ETC1, ETC1A4)
    expand to 4 bytes per pixel. CityHash64 has no extra seed.
  * use_new_hash true: CityHash64 of the raw tiled upload bytes.

Forge packs pin legacy mode, so the hash Forge writes into filenames is
the legacy buffer, not the raw upload. `azahar_hash_hex` remains the raw
CityHash64 helper (the new-mode input). `legacy_azahar_hash_hex` builds
the legacy buffer. This is a source reading, not an in-emulator load.

Backend selection at import time:
  1. native `cityhash` PyPI module (fast C extension)
  2. bundled pure-Python fallback (`_cityhash_pure`)

The pure-Python implementation matches CityHash64 v1.1. It is much slower
per byte, which is invisible next to PNG encoding.
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)


# Backend resolution: prefer native, fall back to bundled pure-Python.
try:
    from cityhash import CityHash64 as _CityHash64  # type: ignore
    _BACKEND = "native"
except ImportError:
    try:
        from tex_forge.textures._cityhash_pure import CityHash64 as _CityHash64
        _BACKEND = "pure"
    except ImportError:
        _CityHash64 = None  # type: ignore
        _BACKEND = "none"


# Azahar's PixelFormat enum, from
# `src/video_core/rasterizer_cache/pixel_format.h`. The custom-texture
# filename uses the integer code; values 0..13 are stable across builds.
#
# The mapping covers both Azahar's canonical names and the names that
# Forge's `tex_forge.textures.formats.name()` emits for the same
# numeric format IDs (RGBA5551 == RGB5A1, LA8 == IA8, L8 == I8, LA4 ==
# IA4, L4 == I4, HILO8 maps to slot 6 == RG8). HILO8 is a non-standard
# normal-map remap of RG8 in some 3DS engines -- the byte layout is the
# same, so the same code applies.
PIXEL_FORMAT_CODE: dict[str, int] = {
    # Azahar canonical names
    "RGBA8":   0,
    "RGB8":    1,
    "RGB5A1":  2,
    "RGB565":  3,
    "RGBA4":   4,
    "IA8":     5,
    "RG8":     6,
    "I8":      7,
    "A8":      8,
    "IA4":     9,
    "I4":     10,
    "A4":     11,
    "ETC1":   12,
    "ETC1A4": 13,
    # Forge aliases (same numeric IDs, different names)
    "RGBA5551": 2,
    "LA8":      5,
    "HILO8":    6,
    "L8":       7,
    "LA4":      9,
    "L4":      10,
}


def is_available() -> bool:
    """True if any CityHash64 backend (native or pure) is loadable."""
    return _CityHash64 is not None


def is_supported_format(fmt_name: str) -> bool:
    """True if `fmt_name` (output of textures.formats.name()) maps to a
    known Azahar pixel format code."""
    return fmt_name in PIXEL_FORMAT_CODE


def compute_azahar_hash(data: bytes) -> Optional[int]:
    """CityHash64 of `data` with no seed, or None if no backend loaded.

    This is the hash function Azahar calls. It does not choose the
    buffer. Legacy mode and new mode pass different bytes.
    """
    if _CityHash64 is None or data is None:
        return None
    return _CityHash64(data)


def azahar_hash_hex(data: bytes) -> Optional[str]:
    """CityHash64 of `data` as 16 uppercase hex chars, or None.

    This is the new-mode hash when `data` is the raw tiled upload, and
    the legacy-mode hash when `data` is the buffer from
    `legacy_hash_bytes`.
    """
    h = compute_azahar_hash(data)
    if h is None:
        return None
    return f"{h:016X}"


# Sides above this, or a hash buffer above this many bytes, are rejected.
# A 3DS texture surface is at most a few megabytes; a hostile size must
# not allocate.
_MAX_SIDE = 4096
_MAX_HASH_BYTES = 64 * 1024 * 1024

# Color formats: legacy decode with convert=false copies native bytes.
# bytes per pixel in that buffer (not the expanded preview).
_RAW_BPP = {
    "RGBA8": 4,
    "RGB8": 3,
    "RGBA5551": 2,
    "RGB565": 2,
    "RGBA4": 2,
}

# Texture formats whose Forge preview RGBA matches Azahar's expanded
# legacy pixels, apart from the bottom-up row order.
_PREVIEW_EXPAND = frozenset({
    "LA8", "L8", "LA4", "L4", "ETC1", "ETC1A4",
})

# Expanded, but Azahar forces RGB to 0. Forge's preview uses 255.
_ZERO_RGB = frozenset({"A8", "A4"})


def _as_bytes(data: object) -> Optional[bytes]:
    if isinstance(data, bytes):
        return data
    if isinstance(data, bytearray):
        return bytes(data)
    if isinstance(data, memoryview):
        return data.tobytes()
    return None


def _bottom_up(image):
    """Reverse rows. `image` is (height, width, channels), top row first."""
    import numpy as np
    return np.ascontiguousarray(image[::-1])


def _unswizzle_topdown(data: bytes, width: int, height: int, bpp: int):
    """Morton-untile `data` into a top-down (height, width, bpp) array.

    Uses the same 8x8 scatter map as the preview decoder. Returns None
    if the buffer is shorter than one full set of tiles.
    """
    import numpy as np
    from tex_forge.textures.morton import scatter_map

    tiles_x = width // 8
    tiles_y = height // 8
    n = tiles_x * tiles_y * 64
    need = n * bpp
    if need <= 0 or len(data) < need or need > _MAX_HASH_BYTES:
        return None
    src = np.frombuffer(data[:need], dtype=np.uint8).reshape(n, bpp)
    dst_y, dst_x, src_idx = scatter_map(width, height)
    if len(src_idx) != n:
        return None
    out = np.zeros((height, width, bpp), dtype=np.uint8)
    out[dst_y, dst_x] = src[src_idx]
    return out


def legacy_hash_bytes(data: object, width: int, height: int, fmt: int) -> Optional[bytes]:
    """Bytes Azahar hashes for one tiled surface when use_new_hash is false.

    Returns None for unknown formats, non-positive or non-tile-aligned
    dimensions, a short buffer, or a surface that would exceed the size
    cap. A longer buffer is sliced to the mip0 encoded size; trailing
    mip levels are not hashed.

    Assumption, stated because the container parsers store tiled GPU
    bytes: the surface is Morton tiled (or ETC macro-tiled), which is
    what Azahar's unswizzle path consumes. A linear upload is a different
    buffer and is not produced here.
    """
    import numpy as np
    from tex_forge.textures.formats import encoded_size, name as fmt_name, resolve

    raw = _as_bytes(data)
    if raw is None:
        return None
    if (not isinstance(width, int) or not isinstance(height, int)
            or isinstance(width, bool) or isinstance(height, bool)):
        return None
    if width < 8 or height < 8 or width > _MAX_SIDE or height > _MAX_SIDE:
        return None
    if (width % 8) or (height % 8):
        return None
    if resolve(fmt) is None:
        return None
    canonical = fmt_name(fmt)
    need = encoded_size(width, height, fmt)
    if need <= 0 or len(raw) < need:
        return None
    surface = raw[:need]

    if canonical in _RAW_BPP:
        bpp = _RAW_BPP[canonical]
        if width * height * bpp > _MAX_HASH_BYTES:
            return None
        top = _unswizzle_topdown(surface, width, height, bpp)
        if top is None:
            return None
        return _bottom_up(top).tobytes()

    if canonical == "HILO8":
        if width * height * 4 > _MAX_HASH_BYTES:
            return None
        top = _unswizzle_topdown(surface, width, height, 2)
        if top is None:
            return None
        # Azahar RG8 expansion: (stored[1], stored[0], 0, 255), then bottom-up.
        flipped = _bottom_up(top)
        out = np.zeros((height, width, 4), dtype=np.uint8)
        out[..., 0] = flipped[..., 1]
        out[..., 1] = flipped[..., 0]
        out[..., 3] = 255
        return np.ascontiguousarray(out).tobytes()

    if canonical in _PREVIEW_EXPAND or canonical in _ZERO_RGB:
        if width * height * 4 > _MAX_HASH_BYTES:
            return None
        from tex_forge.textures.decoder import decode
        rgba = decode(surface, width, height, int(resolve(fmt)))
        if rgba is None or rgba.shape != (height, width, 4):
            return None
        if canonical in _ZERO_RGB:
            rgba = np.array(rgba, copy=True)
            rgba[..., 0:3] = 0
        return _bottom_up(rgba).tobytes()

    return None


def legacy_azahar_hash_hex(data: object, width: int, height: int, fmt: int) -> Optional[str]:
    """Legacy-mode lookup hash (use_new_hash false) as 16 uppercase hex chars."""
    buf = legacy_hash_bytes(data, width, height, fmt)
    if buf is None:
        return None
    return azahar_hash_hex(buf)


def azahar_filename(
    width: int,
    height: int,
    hash_u64: int,
    fmt_name: str,
    mip_level: int = 0,
) -> Optional[str]:
    """Build the drop-in Azahar filename `tex1_<W>x<H>_<HASH>_<code>_mip<N>.png`.

    Returns None if `fmt_name` is not a supported Azahar pixel format.

    The `_mip<N>` suffix matches exactly what Azahar/Citra's own texture
    dumper writes and what every shipped pack on disk uses (e.g.
    `tex1_512x256_D34F6476B900856D_13_mip0.png`). Emitting it removes any
    doubt about the loader's filename parser accepting the name.
    """
    code = PIXEL_FORMAT_CODE.get(fmt_name)
    if code is None:
        return None
    return f"tex1_{width}x{height}_{hash_u64:016X}_{code}_mip{mip_level}.png"
