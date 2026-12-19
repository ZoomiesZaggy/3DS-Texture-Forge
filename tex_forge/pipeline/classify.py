"""Texture classification stage of the extraction pipeline.

Classification is descriptive only. It runs after a texture has passed
structural validation and decoded successfully, and it produces tags
(solid color, thin strip, low color) plus the exact measurements behind
them. Tags are manifest metadata. They never make a texture an
extraction failure, and they remove nothing unless the caller explicitly
enables an optional filter for a tag (see ExtractOptions.exclude_tags).

Exactness rule: a tag that claims a unique color count is exact, or it
is not claimed. Unique counting is a chunked streaming scan over the
full frame with a capped set and early exit:

  count_unique_colors_capped(pixels, cap) returns cap + 1 as soon as
  the running set exceeds cap. That value means "more than cap, exact
  total not computed", which is conclusive for any threshold decision
  at or below cap. Any return value at or below cap is an exact count
  from a completed full scan. No sampling, strided or otherwise, is
  used anywhere in this module: a deterministic strided sample is not
  evidence about the pixels it skips.

Complexity: O(n) time worst case (a genuinely low color texture scans
the whole frame), O(cap + chunk) memory. The set holds at most cap + 1
entries, and each chunk is reduced with numpy unique before merging, so
memory stays bounded regardless of texture size.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Sequence

import numpy as np

# Tag names. These strings are manifest and summary schema; renaming one
# is a schema change, not a refactor.
TAG_SOLID_COLOR = "solid_color"
TAG_THIN_STRIP = "thin_strip"
TAG_LOW_COLOR = "low_color"

ALL_TAGS = (TAG_SOLID_COLOR, TAG_THIN_STRIP, TAG_LOW_COLOR)

# A texture counts as low color at this exact unique color count or
# fewer. Matches the historical thin strip rule threshold of 3.
LOW_COLOR_THRESHOLD = 3

# Thin strip: long side over short side strictly greater than this.
THIN_STRIP_ASPECT = 8.0

_CHUNK_PIXELS = 65536


def count_unique_colors_capped(pixels_u32: np.ndarray, cap: int) -> int:
    """Exact unique color count, capped.

    Returns the exact number of distinct values when it is at most
    cap. Returns cap + 1 as soon as the count is known to exceed cap;
    in that case the exact total is not computed and must not be
    quoted. The scan covers every pixel: chunks are contiguous slices
    of the full frame, never a stride.
    """
    seen: set = set()
    flat = np.ascontiguousarray(pixels_u32).ravel()
    for start in range(0, len(flat), _CHUNK_PIXELS):
        chunk = flat[start:start + _CHUNK_PIXELS]
        seen.update(np.unique(chunk).tolist())
        if len(seen) > cap:
            return cap + 1
    return len(seen)


@dataclass(slots=True)
class Classification:
    """Descriptive classification of one decoded texture."""

    tags: List[str] = field(default_factory=list)
    unique_colors: int = 0          # exact when unique_colors_exact
    unique_colors_exact: bool = True
    is_solid: bool = False

    def as_dict(self) -> dict:
        return {
            "tags": list(self.tags),
            "unique_colors": self.unique_colors,
            "unique_colors_exact": self.unique_colors_exact,
            "is_solid": self.is_solid,
        }


def classify_texture(rgba: np.ndarray, width: int, height: int) -> Classification:
    """Classify one decoded RGBA frame. Exact, full frame, no sampling.

    Tags:
      solid_color: every pixel identical (min equals max over the
        full frame, which also proves the unique count is exactly 1).
      thin_strip: aspect ratio greater than THIN_STRIP_ASPECT.
      low_color: exact unique color count at most LOW_COLOR_THRESHOLD.
        Only claimed when the capped scan completes at or below the
        threshold, or when the texture is solid.
    """
    flat = np.ascontiguousarray(rgba.reshape(-1, 4)).view(np.uint32).ravel()
    result = Classification()
    if len(flat) == 0:
        return result

    if int(flat.min()) == int(flat.max()):
        result.is_solid = True
        result.unique_colors = 1
        result.unique_colors_exact = True
        result.tags.append(TAG_SOLID_COLOR)
        result.tags.append(TAG_LOW_COLOR)
    else:
        capped = count_unique_colors_capped(flat, LOW_COLOR_THRESHOLD)
        if capped <= LOW_COLOR_THRESHOLD:
            result.unique_colors = capped
            result.unique_colors_exact = True
            result.tags.append(TAG_LOW_COLOR)
        else:
            # More than the threshold, conclusively. The exact total
            # was not computed, so none is recorded.
            result.unique_colors = capped
            result.unique_colors_exact = False

    short_side = max(min(width, height), 1)
    if max(width, height) / short_side > THIN_STRIP_ASPECT:
        result.tags.append(TAG_THIN_STRIP)
    return result
