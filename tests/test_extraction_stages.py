"""Extraction pipeline stage tests (extraction filtering ADR, 2026-12-18).

History: this file succeeds tests/test_bch_filter_full_frame.py from
commit a3e1ecb. Those 4 tests asserted that a truly solid or few color
BCH texture was still REJECTED by the heuristic filter once the filter
looked at the full frame. Zag's architectural reevaluation changed the
intent: complete extraction is the default, solid color and thin strip
are classification tags, and only structural problems are failures.
The 4 fixtures are preserved here with their assertions revised to the
new intent:

  test_large_texture_with_uniform_head_is_not_rejected      (unchanged intent)
  test_large_truly_solid_texture_is_extracted_and_tagged    (was: still rejected)
  test_thin_strip_with_colors_beyond_head_sample_is_not_rejected (unchanged intent)
  test_thin_strip_with_three_colors_full_frame_is_extracted_and_tagged (was: still rejected)

Plus stage separation tests: structural failure, optional filtering,
dedup counting, quality diagnostics, and exact unique color counting
above 1,000,000 pixels (no strided sampling anywhere).

Harness mirrors tests/test_extractor_fixes.py: RomFSParser and
extract_textures are stubbed in the extractor namespace, and decode is
stubbed to return prepared RGBA arrays.
"""

import json
import os
import tempfile

import numpy as np

import tex_forge.pipeline.extractor as extractor
from tex_forge.core.types import Texture
from tex_forge.pipeline.classify import (
    classify_texture,
    count_unique_colors_capped,
)
from tex_forge.pipeline.extractor import ExtractionPipeline, ExtractOptions
from tex_forge.textures.formats import PicaFormat


class _OneFileRomFS:
    def __init__(self, data):
        self._data = data

    def list_files(self):
        yield ("ui/menu.bch", 0x100, 256)

    def read_file_by_index(self, idx):
        return None, b"x" * 256


def _run_pipeline(monkeypatch, specs, options_extra=None, parser="bch"):
    """specs: list of (rgba, width, height). Returns (pipe, summary, td_files)
    where td_files maps output filename to parsed JSON content."""
    arrs = [s[0] for s in specs]

    def many(file_data, file_path, title_id="", scan_all=False):
        for i, (rgba, w, h) in enumerate(specs):
            yield Texture(
                name=f"t{i}", width=w, height=h,
                format=int(PicaFormat.RGBA8), data=bytes([i]) * 16,
                parser_used=parser, source_file=file_path,
            )

    monkeypatch.setattr(extractor, "RomFSParser", _OneFileRomFS)
    monkeypatch.setattr(extractor, "smash_virtual_entries", lambda f, d: {})
    monkeypatch.setattr(extractor, "build_texturebin_index", lambda f: {})
    monkeypatch.setattr(extractor, "extract_textures", many)
    monkeypatch.setattr(
        extractor, "decode",
        lambda data, *a, **k: arrs[data[0]].copy(),
    )

    opts = dict(
        write_contact_sheet=False,
        write_quality_report=False,
    )
    if options_extra:
        opts.update(options_extra)
    td = tempfile.mkdtemp()
    pipe = ExtractionPipeline(
        romfs_data=b"r", title_id="TEST", chain="NCCH/RomFS",
        options=ExtractOptions(output_dir=td, **opts),
    )
    summary = pipe.run()
    files = {}
    for name in ("failures.json", "filtered.json", "manifest.json"):
        path = os.path.join(td, name)
        if os.path.exists(path):
            with open(path) as f:
                files[name] = json.load(f)
    return pipe, summary, files


def _solid(w, h, rgba=(12, 34, 56, 255)):
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[:, :] = list(rgba)
    return arr


# --- Preserved a3e1ecb fixtures, revised intent where noted ---------------

def test_large_texture_with_uniform_head_is_not_rejected(monkeypatch):
    """512x128: first 2000 px solid red, remaining px checkerboard.
    Sample based logic rejected this as solid color. It must extract,
    and it must not be tagged solid either."""
    w, h = 512, 128
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[:2000] = [255, 0, 0, 255]
    tail = flat[2000:]
    tail[::2] = [0, 255, 0, 255]
    tail[1::2] = [0, 0, 255, 255]
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, w, h)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_failed"] == 0
    assert files["failures.json"]["failures"] == []
    rec = files["manifest.json"]["textures"][0]
    assert "solid_color" not in rec["classification"]["tags"]


def test_large_truly_solid_texture_is_extracted_and_tagged(monkeypatch):
    """256x256 all one color. Was: still rejected full frame. Now:
    extracted by default and tagged solid_color and low_color with an
    exact unique count of 1."""
    arr = _solid(256, 256)
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, 256, 256)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_extracted"] == 1
    assert summary["textures_failed"] == 0
    assert summary["textures_filtered"] == 0
    assert files["failures.json"]["failures"] == []
    rec = files["manifest.json"]["textures"][0]
    cls = rec["classification"]
    assert "solid_color" in cls["tags"]
    assert "low_color" in cls["tags"]
    assert cls["unique_colors"] == 1
    assert cls["unique_colors_exact"] is True
    assert summary["classified_counts"]["solid_color"] == 1


def test_thin_strip_with_colors_beyond_head_sample_is_not_rejected(monkeypatch):
    """8x512 strip: head sample holds few colors, full frame holds many.
    It must extract and must not be tagged low_color."""
    w, h = 8, 512
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[:2000:2] = [10, 10, 10, 255]
    flat[1:2000:2] = [20, 20, 20, 255]
    flat[2000:3000] = [30, 30, 30, 255]
    for i in range(3000, w * h):
        v = (i % 16) * 16
        flat[i] = [v, v, v, 255]
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, w, h)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_failed"] == 0
    rec = files["manifest.json"]["textures"][0]
    assert "thin_strip" in rec["classification"]["tags"]
    assert "low_color" not in rec["classification"]["tags"]


def test_thin_strip_with_three_colors_full_frame_is_extracted_and_tagged(monkeypatch):
    """8x256 strip with exactly 3 colors across the whole frame. Was:
    still rejected. Now: extracted, tagged thin_strip and low_color,
    exact unique count 3."""
    w, h = 8, 256
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[::3] = [10, 10, 10, 255]
    flat[1::3] = [20, 20, 20, 255]
    flat[2::3] = [30, 30, 30, 255]
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, w, h)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_failed"] == 0
    rec = files["manifest.json"]["textures"][0]
    cls = rec["classification"]
    assert "thin_strip" in cls["tags"]
    assert "low_color" in cls["tags"]
    assert cls["unique_colors"] == 3
    assert cls["unique_colors_exact"] is True


# --- Stage separation -------------------------------------------------------

def test_structural_failure_is_still_a_failure(monkeypatch):
    """A decoder returning None is a stage 1 structural failure: it
    lands in failures.json and increments textures_failed."""
    def one(file_data, file_path, title_id="", scan_all=False):
        yield Texture(
            name="bad", width=8, height=8,
            format=int(PicaFormat.RGBA8), data=b"\x00" * 16,
            parser_used="ctpk", source_file=file_path,
        )

    monkeypatch.setattr(extractor, "RomFSParser", _OneFileRomFS)
    monkeypatch.setattr(extractor, "smash_virtual_entries", lambda f, d: {})
    monkeypatch.setattr(extractor, "build_texturebin_index", lambda f: {})
    monkeypatch.setattr(extractor, "extract_textures", one)
    monkeypatch.setattr(extractor, "decode", lambda *a, **k: None)
    td = tempfile.mkdtemp()
    pipe = ExtractionPipeline(
        romfs_data=b"r", title_id="TEST", chain="NCCH/RomFS",
        options=ExtractOptions(output_dir=td, write_contact_sheet=False,
                               write_quality_report=False),
    )
    summary = pipe.run()
    assert summary["textures_decoded_ok"] == 0
    assert summary["textures_failed"] == 1
    assert summary["textures_filtered"] == 0
    with open(os.path.join(td, "failures.json")) as f:
        assert json.load(f)["count"] == 1


def test_empty_texture_data_is_a_structural_failure(monkeypatch):
    """No pixel data is structural, not a classification outcome."""
    def bad(file_data, file_path, title_id="", scan_all=False):
        yield Texture(
            name="empty", width=0, height=8,
            format=int(PicaFormat.RGBA8), data=b"",
            parser_used="bch", source_file=file_path,
        )

    monkeypatch.setattr(extractor, "RomFSParser", _OneFileRomFS)
    monkeypatch.setattr(extractor, "smash_virtual_entries", lambda f, d: {})
    monkeypatch.setattr(extractor, "build_texturebin_index", lambda f: {})
    monkeypatch.setattr(extractor, "extract_textures", bad)
    td = tempfile.mkdtemp()
    pipe = ExtractionPipeline(
        romfs_data=b"r", title_id="TEST", chain="NCCH/RomFS",
        options=ExtractOptions(output_dir=td, write_contact_sheet=False,
                               write_quality_report=False),
    )
    summary = pipe.run()
    assert summary["textures_failed"] == 1
    assert summary["textures_decoded_ok"] == 0


def test_optional_filter_excludes_and_counts_separately(monkeypatch):
    """With exclude_tags naming solid_color, a solid texture is
    filtered: its own count and file, not a failure, not extracted,
    not in the manifest records."""
    arr = _solid(64, 64)
    pipe, summary, files = _run_pipeline(
        monkeypatch, [(arr, 64, 64)],
        options_extra={"exclude_tags": ("solid_color",)},
    )
    assert summary["textures_decoded_ok"] == 0
    assert summary["textures_failed"] == 0
    assert summary["textures_filtered"] == 1
    assert summary["filtered_by_tag"] == {"solid_color": 1}
    assert files["failures.json"]["failures"] == []
    assert files["filtered.json"]["count"] == 1
    entry = files["filtered.json"]["filtered"][0]
    assert entry["excluded_by"] == ["solid_color"]
    assert "solid_color" in entry["tags"]
    assert files["manifest.json"]["textures"] == []
    assert len(pipe.filtered) == 1
    assert pipe.failures == []


def test_dedup_is_counted_separately(monkeypatch):
    """Two identical textures with dedup on: both are processed, the
    duplicate is counted as a duplicate, not as a failure or a filter
    exclusion."""
    arr = np.zeros((16, 16, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[::2] = [200, 10, 10, 255]
    flat[1::2] = [10, 200, 10, 255]
    pipe, summary, files = _run_pipeline(
        monkeypatch, [(arr, 16, 16), (arr, 16, 16)],
        options_extra={"dedup": True},
    )
    assert summary["textures_failed"] == 0
    assert summary["textures_filtered"] == 0
    assert summary["textures_unique"] == 1
    assert summary["textures_duplicate"] == 1


def test_quality_flag_does_not_affect_extraction(monkeypatch):
    """A texture the quality stage flags suspicious is still extracted
    and counted as extracted; the flag is a diagnostic only."""
    arr = _solid(64, 64, (90, 90, 90, 255))
    flat = arr.reshape(-1, 4)
    flat[:80] = [10, 220, 30, 255]  # 98 percent dominant: SUSPICIOUS_SOLID
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, 64, 64)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_failed"] == 0
    assert summary["suspicious_outputs"] == 1
    assert summary["quality_diagnostics"] == 1


# --- Exact unique counting above 1,000,000 pixels ---------------------------

def test_count_unique_colors_capped_is_exact():
    px = np.array([7, 7, 9, 9, 11], dtype=np.uint32)
    assert count_unique_colors_capped(px, 3) == 3
    assert count_unique_colors_capped(px, 2) == 3  # cap + 1: more than cap


def test_over_1m_pixels_breaking_colors_only_where_a_stride_misses_them():
    """8x131072 = 1,048,576 pixels. Even positions are color A; odd
    positions cycle B, C, D. A stride 2 sample (the old over 1M pixel
    approach) sees only A and reports 1 unique color. The exact scan
    sees 4, which is over the low color threshold, so no low_color tag
    may be claimed."""
    w, h = 8, 131072
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[:] = [10, 10, 10, 255]
    odd = flat[1::2]
    cycle = np.array(
        [[20, 20, 20, 255], [30, 30, 30, 255], [40, 40, 40, 255]],
        dtype=np.uint8,
    )
    odd[:] = cycle[np.arange(len(odd)) % 3]

    # The old strided approach, reproduced here to prove the fixture
    # really does defeat it:
    full_u32 = np.ascontiguousarray(flat).view(np.uint32).ravel()
    step = int(np.ceil(len(full_u32) / 1_000_000))
    assert step == 2
    assert len(np.unique(full_u32[::step])) == 1

    cls = classify_texture(arr, w, h)
    assert "thin_strip" in cls.tags
    assert "low_color" not in cls.tags
    assert cls.unique_colors_exact is False
    assert cls.unique_colors == 4  # cap (3) + 1: conclusively over threshold


def test_over_1m_pixels_pipeline_extracts_the_stride_defeating_strip(monkeypatch):
    """Same fixture through the pipeline: extracted, tagged thin_strip,
    not low_color, not failed, not filtered."""
    w, h = 8, 131072
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    flat = arr.reshape(-1, 4)
    flat[:] = [10, 10, 10, 255]
    odd = flat[1::2]
    cycle = np.array(
        [[20, 20, 20, 255], [30, 30, 30, 255], [40, 40, 40, 255]],
        dtype=np.uint8,
    )
    odd[:] = cycle[np.arange(len(odd)) % 3]
    pipe, summary, files = _run_pipeline(monkeypatch, [(arr, w, h)])
    assert summary["textures_decoded_ok"] == 1
    assert summary["textures_failed"] == 0
    assert summary["textures_filtered"] == 0
    rec = files["manifest.json"]["textures"][0]
    assert "thin_strip" in rec["classification"]["tags"]
    assert "low_color" not in rec["classification"]["tags"]
