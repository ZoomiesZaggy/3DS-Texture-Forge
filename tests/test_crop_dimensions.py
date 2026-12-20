"""D8 regression: cropped BFLIM/BCLIM dimensions (GBUILD-001 F001-F003).

A BFLIM whose visible image is smaller than its power-of-2 storage
surface carries crop_width / crop_height for the visible region. The
Azahar lookup hash is computed on the storage surface, so every
dimension that leaves the extractor must be the storage dimension:
the manifest record, the Azahar PNG name, the dump-raw name,
filtered.json, build-pack Azahar names, and import-dump matching.

The defect: after decode, the extractor overwrote tex.width /
tex.height with the crop size, so decoded records and every name
derived from them carried cropped dimensions that disagreed with the
hash input, while list_only and raw-dedup records of the same texture
(never cropped) carried storage dimensions.

These fixtures are synthetic: a 16x16 RGBA8 storage surface with a
12x10 visible crop, in the style of tests/test_bflim_footer.py. The
pixel bytes are plain RGBA8; the decoder's morton untile accepts any
correctly sized buffer.
"""

import argparse
import json
import os
import tempfile

from PIL import Image

import tex_forge.pipeline.extractor as extractor
from tex_forge.commands import import_dump
from tex_forge.core.types import Texture
from tex_forge.output.pack_builder import build_pack
from tex_forge.pipeline.extractor import ExtractionPipeline, ExtractOptions
from tex_forge.textures.azahar_hash import azahar_filename, legacy_azahar_hash_hex
from tex_forge.textures.formats import PicaFormat

STORAGE_W, STORAGE_H = 16, 16
CROP_W, CROP_H = 12, 10
TITLE_ID = "0004000000055D00"


def _storage_bytes() -> bytes:
    return b"".join(
        bytes([(0x40 + i) & 0xFF, (i * 5) & 0xFF, 0x90, 0xFF])
        for i in range(STORAGE_W * STORAGE_H)
    )


def _cropped_texture() -> Texture:
    return Texture(
        width=STORAGE_W, height=STORAGE_H,
        crop_width=CROP_W, crop_height=CROP_H,
        format=int(PicaFormat.RGBA8), data=_storage_bytes(),
        parser_used="bflim", source_file="ui/icon.bflim",
    )


class _FakeRomFS:
    blob = b""

    def __init__(self, data):
        pass

    def list_files(self):
        return [("ui/icon.bflim", 0x100, len(_FakeRomFS.blob))]

    def read_file_by_index(self, idx):
        return None, _FakeRomFS.blob


def _run_pipeline(monkeypatch, out_dir, **opts):
    blob = _storage_bytes()
    _FakeRomFS.blob = blob
    monkeypatch.setattr(extractor, "RomFSParser", _FakeRomFS)
    monkeypatch.setattr(extractor, "smash_virtual_entries", lambda f, d: {})
    monkeypatch.setattr(extractor, "build_texturebin_index", lambda f: {})
    monkeypatch.setattr(
        extractor, "extract_textures",
        lambda fd, fp, title_id="", scan_all=False: [_cropped_texture()],
    )
    pipe = ExtractionPipeline(
        romfs_data=blob, title_id=TITLE_ID,
        chain="NCSD/partition0/NCCH/RomFS",
        options=ExtractOptions(output_dir=out_dir, **opts),
    )
    pipe.run()
    assert len(pipe.records) == 1
    return pipe.records[0]


def _quiet_opts(**over):
    opts = dict(write_contact_sheet=False, write_quality_report=False)
    opts.update(over)
    return opts


def test_decoded_record_keeps_storage_dimensions(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(monkeypatch, td, **_quiet_opts())
    assert (rec["width"], rec["height"]) == (STORAGE_W, STORAGE_H)
    # Hash semantics untouched: the recorded hash is still the legacy
    # CityHash64 of the full storage surface.
    expect = legacy_azahar_hash_hex(
        _storage_bytes(), STORAGE_W, STORAGE_H, int(PicaFormat.RGBA8))
    assert rec["azahar_hash_cityhash64"] == expect


def test_decoded_png_pixels_are_still_the_visible_crop(monkeypatch):
    # The fix changes recorded dimensions, not the image: the written
    # PNG still contains only the visible (cropped) region.
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(monkeypatch, td, **_quiet_opts())
        png_path = os.path.join(td, rec["decoded_png_path"])
        with Image.open(png_path) as im:
            assert im.size == (CROP_W, CROP_H)


def test_azahar_png_name_uses_storage_dimensions(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(
            monkeypatch, td, output_mode="azahar", **_quiet_opts())
        hash_hex = legacy_azahar_hash_hex(
            _storage_bytes(), STORAGE_W, STORAGE_H, int(PicaFormat.RGBA8))
        expected = azahar_filename(
            STORAGE_W, STORAGE_H, int(hash_hex, 16), "RGBA8")
        assert os.path.basename(rec["decoded_png_path"]) == expected


def test_dump_raw_name_uses_storage_dimensions(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(
            monkeypatch, td, dump_raw=True, **_quiet_opts())
        assert rec["raw_dump_path"]
        assert f"{STORAGE_W}x{STORAGE_H}" in os.path.basename(
            rec["raw_dump_path"])


def test_list_only_and_decoded_records_agree(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        listed = _run_pipeline(
            monkeypatch, os.path.join(td, "listed"),
            list_only=True, **_quiet_opts())
        decoded = _run_pipeline(
            monkeypatch, os.path.join(td, "decoded"), **_quiet_opts())
    assert (listed["width"], listed["height"]) == (STORAGE_W, STORAGE_H)
    assert (decoded["width"], decoded["height"]) == (
        listed["width"], listed["height"])


def test_build_pack_name_uses_storage_dimensions(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(
            monkeypatch, td, output_mode="azahar", **_quiet_opts())
        pack_dir, _meta = build_pack(td, TITLE_ID, [rec], mode="azahar")
        expected = azahar_filename(
            STORAGE_W, STORAGE_H,
            int(rec["azahar_hash_cityhash64"], 16), "RGBA8")
        assert os.path.isfile(os.path.join(pack_dir, expected))


def test_import_dump_matches_storage_dimension_dump(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        proj = os.path.join(td, "proj")
        rec = _run_pipeline(monkeypatch, proj, **_quiet_opts())
        dumps = os.path.join(td, "dumps")
        os.makedirs(dumps)
        # An Azahar dump of this texture is named for the storage
        # surface it was uploaded from, not the visible crop.
        dump_name = (
            f"tex1_{STORAGE_W}x{STORAGE_H}_ABCDEF0123456789_RGBA8_mip0.png")
        with open(os.path.join(dumps, dump_name), "wb") as f:
            f.write(b"")
        rc = import_dump._run(argparse.Namespace(
            dump_folder=dumps, project_dir=proj, verbose=False, quiet=True))
        assert rc == 0
        with open(os.path.join(proj, "import_dump_report.json")) as f:
            report = json.load(f)
        assert report["matched_to_manifest"] == 1
        with open(os.path.join(proj, "manifest.json")) as f:
            manifest = json.load(f)
        assert manifest["textures"][0]["dump_hash"] == "abcdef0123456789"
        assert rec["width"] == STORAGE_W
