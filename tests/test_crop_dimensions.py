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
    filename = "ui/icon.bflim"

    def __init__(self, data):
        pass

    def list_files(self):
        return [(_FakeRomFS.filename, 0x100, len(_FakeRomFS.blob))]

    def read_file_by_index(self, idx):
        return None, _FakeRomFS.blob


def _run_pipeline_with(monkeypatch, out_dir, textures=None, blob=None,
                       real_scan=False, filename="ui/icon.bflim", **opts):
    """Run the pipeline over a one-file fake RomFS and return the pipe.

    By default extract_textures is stubbed to yield `textures` (one
    cropped texture when omitted). With real_scan=True the stub is
    left out and the real scanner dispatches on the file bytes, which
    is how the parsed-footer fixtures below exercise parse_bflim.
    `filename` is the RomFS path the blob is listed under, so the
    BCLIM pipeline fixture can flow a real .bclim name through the
    filter, scanner, and parser.
    """
    if blob is None:
        blob = _storage_bytes()
    _FakeRomFS.blob = blob
    _FakeRomFS.filename = filename
    monkeypatch.setattr(extractor, "RomFSParser", _FakeRomFS)
    monkeypatch.setattr(extractor, "smash_virtual_entries", lambda f, d: {})
    monkeypatch.setattr(extractor, "build_texturebin_index", lambda f: {})
    if not real_scan:
        if textures is None:
            textures = [_cropped_texture()]
        monkeypatch.setattr(
            extractor, "extract_textures",
            lambda fd, fp, title_id="", scan_all=False: list(textures),
        )
    pipe = ExtractionPipeline(
        romfs_data=blob, title_id=TITLE_ID,
        chain="NCSD/partition0/NCCH/RomFS",
        options=ExtractOptions(output_dir=out_dir, **opts),
    )
    pipe.run()
    return pipe


def _run_pipeline(monkeypatch, out_dir, **opts):
    pipe = _run_pipeline_with(monkeypatch, out_dir, **opts)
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


# ─────────────────────────────────────────────────────────────────────────
# Amendment coverage (GBUILD-003 conditions + founder requirements):
# crop persistence, the dimensions_basis marker, filtered.json and
# normal-mode names, raw-dedup agreement, pack pixel policy, parsed
# FLIM/CLIM footers through the real parser, and legacy manifests.
# ─────────────────────────────────────────────────────────────────────────

from tex_forge.textures.containers._v1_bflim import parse_bflim
from tex_forge.textures.containers.bflim import _BFLIM


def _footer_file(magic: bytes, display_w=CROP_W, display_h=CROP_H) -> bytes:
    """Synthetic FLIM/CLIM file: storage-sized RGBA8 pixel buffer plus
    a 0x28 footer in the style of tests/test_bflim_footer.py, whose
    imag block declares a smaller display (visible) size."""
    footer = bytearray(0x28)
    footer[0:4] = magic
    footer[4:6] = b"\xFF\xFE"                    # BOM: little-endian
    footer[6:8] = b"\x14\x00"                    # header size
    footer[0x10:0x14] = b"\x01\x00\x00\x00"      # image count
    footer[0x14:0x18] = b"imag"
    footer[0x18:0x1C] = b"\x10\x00\x00\x00"      # imag block size
    footer[0x1C:0x1E] = display_w.to_bytes(2, "little")
    footer[0x1E:0x20] = display_h.to_bytes(2, "little")
    footer[0x20:0x22] = b"\x80\x00"             # alignment
    if magic == b"FLIM":
        footer[0x22] = 0x09                      # format byte at imag+0x0E
    else:
        footer[0x20] = 0x09                      # CLIM format at imag+0x0C
    pixels = b"\x00" * (STORAGE_W * STORAGE_H * 4)
    return pixels + bytes(footer)


def test_record_persists_crop_fields_and_basis(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(monkeypatch, td, **_quiet_opts())
    assert (rec["width"], rec["height"]) == (STORAGE_W, STORAGE_H)
    assert rec["crop_width"] == CROP_W
    assert rec["crop_height"] == CROP_H
    assert rec["dimensions_basis"] == "storage"


def test_uncropped_record_has_no_crop_fields(monkeypatch):
    plain = Texture(
        width=STORAGE_W, height=STORAGE_H,
        format=int(PicaFormat.RGBA8), data=_storage_bytes(),
        parser_used="bflim", source_file="ui/plain.bflim",
    )
    with tempfile.TemporaryDirectory() as td:
        pipe = _run_pipeline_with(monkeypatch, td, textures=[plain],
                                  **_quiet_opts())
    assert len(pipe.records) == 1
    rec = pipe.records[0]
    assert "crop_width" not in rec and "crop_height" not in rec
    assert rec["dimensions_basis"] == "storage"


def test_filtered_json_uses_storage_dimensions(monkeypatch):
    # A solid-colour surface is classified solid_color; excluding that
    # tag routes the record to filtered.json, whose dimensions must
    # also be storage dimensions with the crop persisted beside them.
    solid = Texture(
        width=STORAGE_W, height=STORAGE_H,
        crop_width=CROP_W, crop_height=CROP_H,
        format=int(PicaFormat.RGBA8),
        data=bytes([0x22, 0x44, 0x66, 0xFF]) * (STORAGE_W * STORAGE_H),
        parser_used="bflim", source_file="ui/solid.bflim",
    )
    with tempfile.TemporaryDirectory() as td:
        pipe = _run_pipeline_with(
            monkeypatch, td, textures=[solid],
            exclude_tags=("solid_color",), **_quiet_opts())
        assert pipe.records == []
        assert len(pipe.filtered) == 1
        with open(os.path.join(td, "filtered.json")) as f:
            entry = json.load(f)["filtered"][0]
    assert (entry["width"], entry["height"]) == (STORAGE_W, STORAGE_H)
    assert entry["crop_width"] == CROP_W
    assert entry["crop_height"] == CROP_H
    assert entry["dimensions_basis"] == "storage"


def test_normal_mode_filename_uses_storage_dimensions(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(monkeypatch, td, **_quiet_opts())
    name = os.path.basename(rec["decoded_png_path"])
    assert f"{STORAGE_W}x{STORAGE_H}" in name
    assert f"{CROP_W}x{CROP_H}" not in name


def test_raw_dedup_record_agrees_with_decoded(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        pipe = _run_pipeline_with(
            monkeypatch, td,
            textures=[_cropped_texture(), _cropped_texture()],
            dedup=True, **_quiet_opts())
    assert len(pipe.records) == 2
    decoded, deduped = pipe.records
    assert deduped.get("duplicate_of") == decoded["id"]
    for rec in (decoded, deduped):
        assert (rec["width"], rec["height"]) == (STORAGE_W, STORAGE_H)
        assert rec["crop_width"] == CROP_W
        assert rec["crop_height"] == CROP_H
        assert rec["dimensions_basis"] == "storage"


def test_pack_png_pixels_are_the_crop_under_a_storage_name(monkeypatch):
    # Policy, pinned: the pack filename carries the storage dimensions
    # (that is what Azahar's dump names use), while the PNG inside the
    # pack still contains only the visible crop pixels. Whether Azahar
    # accepts a crop-sized PNG for a storage-sized surface is an
    # emulator question this synthetic test does NOT answer.
    with tempfile.TemporaryDirectory() as td:
        rec = _run_pipeline(
            monkeypatch, td, output_mode="azahar", **_quiet_opts())
        pack_dir, meta = build_pack(td, TITLE_ID, [rec], mode="azahar")
        expected = azahar_filename(
            STORAGE_W, STORAGE_H,
            int(rec["azahar_hash_cityhash64"], 16), "RGBA8")
        pack_png = os.path.join(pack_dir, expected)
        assert os.path.isfile(pack_png)
        with Image.open(pack_png) as im:
            assert im.size == (CROP_W, CROP_H)
        assert meta["legacy_dimensions_count"] == 0


def test_parse_bflim_footer_promotes_display_to_crop():
    blob = _footer_file(b"FLIM")
    parsed = parse_bflim(blob, "ui/icon.bflim")
    assert parsed is not None
    assert (parsed["width"], parsed["height"]) == (STORAGE_W, STORAGE_H)
    assert (parsed["display_width"], parsed["display_height"]) == (
        CROP_W, CROP_H)
    textures = list(_BFLIM.iter_textures(blob, "ui/icon.bflim"))
    assert len(textures) == 1
    tex = textures[0]
    assert (tex.width, tex.height) == (STORAGE_W, STORAGE_H)
    assert (tex.crop_width, tex.crop_height) == (CROP_W, CROP_H)


def test_parse_bclim_footer_promotes_display_to_crop():
    # There is no separate parse_bclim entry point: parse_bflim handles
    # the CLIM magic (format byte at imag+0x0C) and the scanner maps
    # .bclim files to the same parser. This exercises that real path.
    blob = _footer_file(b"CLIM")
    parsed = parse_bflim(blob, "ui/icon.bclim")
    assert parsed is not None
    assert parsed["bflim_format"] == 0x09
    assert (parsed["width"], parsed["height"]) == (STORAGE_W, STORAGE_H)
    assert (parsed["display_width"], parsed["display_height"]) == (
        CROP_W, CROP_H)
    textures = list(_BFLIM.iter_textures(blob, "ui/icon.bclim"))
    assert len(textures) == 1
    tex = textures[0]
    assert (tex.width, tex.height) == (STORAGE_W, STORAGE_H)
    assert (tex.crop_width, tex.crop_height) == (CROP_W, CROP_H)


def test_pipeline_record_from_parsed_bflim_footer(monkeypatch):
    blob = _footer_file(b"FLIM")
    with tempfile.TemporaryDirectory() as td:
        pipe = _run_pipeline_with(monkeypatch, td, blob=blob,
                                  real_scan=True, **_quiet_opts())
    assert len(pipe.records) == 1
    rec = pipe.records[0]
    assert rec["parser_used"] == "bflim"
    assert (rec["width"], rec["height"]) == (STORAGE_W, STORAGE_H)
    assert rec["crop_width"] == CROP_W
    assert rec["crop_height"] == CROP_H
    assert rec["dimensions_basis"] == "storage"


def test_pipeline_record_from_parsed_bclim_footer(monkeypatch):
    # The blob flows through the pipeline under a real .bclim source
    # filename (not CLIM magic wearing a .bflim name), so the filter,
    # scanner, and parser all see the .bclim path.
    blob = _footer_file(b"CLIM")
    with tempfile.TemporaryDirectory() as td:
        pipe = _run_pipeline_with(monkeypatch, td, blob=blob,
                                  real_scan=True,
                                  filename="ui/icon.bclim",
                                  **_quiet_opts())
    assert len(pipe.records) == 1
    rec = pipe.records[0]
    assert rec["source_file_path"].endswith(".bclim")
    assert (rec["width"], rec["height"]) == (STORAGE_W, STORAGE_H)
    assert rec["crop_width"] == CROP_W
    assert rec["crop_height"] == CROP_H
    assert rec["dimensions_basis"] == "storage"


def _legacy_record(png_abs: str, rel: str) -> dict:
    """A manifest record in the pre-correction shape: crop dimensions
    in width / height, no crop fields, no dimensions_basis marker."""
    return {
        "id": "tex_0000",
        "source_file_path": "ui/icon.bflim",
        "parser_used": "bflim",
        "detected_format": "RGBA8",
        "width": CROP_W,
        "height": CROP_H,
        "decoded_png_path": rel,
        "azahar_hash_cityhash64": "0123456789abcdef",
    }


def _write_png(path: str, size=(CROP_W, CROP_H)) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGBA", size).save(path)


def test_build_pack_excludes_legacy_crop_record(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        png_abs = os.path.join(td, "textures", "icon.png")
        _write_png(png_abs)
        legacy = _legacy_record(png_abs, "textures/icon.png")
        pack_dir, meta = build_pack(td, TITLE_ID, [legacy], mode="azahar")
        # No Azahar name may be built from the unverified dimensions.
        assert meta["legacy_dimensions_count"] == 1
        assert meta["texture_count"] == 0
        assert not any(name.startswith("tex1_")
                       for name in os.listdir(pack_dir))
        assert "WARNING" in meta["warning"]
        assert "Re-extract" in meta["warning"]


def test_import_dump_excludes_legacy_crop_record(monkeypatch, capsys):
    with tempfile.TemporaryDirectory() as td:
        proj = os.path.join(td, "proj")
        os.makedirs(proj)
        png_abs = os.path.join(proj, "textures", "icon.png")
        _write_png(png_abs)
        legacy = _legacy_record(png_abs, "textures/icon.png")
        with open(os.path.join(proj, "manifest.json"), "w") as f:
            json.dump({"schema_version": 2, "title_id": TITLE_ID,
                       "textures": [legacy]}, f)
        dumps = os.path.join(td, "dumps")
        os.makedirs(dumps)
        # A dump named for the storage surface must NOT be matched
        # onto the legacy record by its crop dimensions (or at all).
        dump_name = (
            f"tex1_{STORAGE_W}x{STORAGE_H}_ABCDEF0123456789_RGBA8_mip0.png")
        with open(os.path.join(dumps, dump_name), "wb") as f:
            f.write(b"")
        rc = import_dump._run(argparse.Namespace(
            dump_folder=dumps, project_dir=proj, verbose=False,
            quiet=True))
        assert rc == 0
        out = capsys.readouterr().out
        assert "WARNING" in out and "EXCLUDED" in out
        with open(os.path.join(proj, "import_dump_report.json")) as f:
            report = json.load(f)
        assert report["matched_to_manifest"] == 0
        assert report["legacy_dimension_records"] == 1
        assert report["legacy_dimension_ids"] == ["tex_0000"]
        with open(os.path.join(proj, "manifest.json")) as f:
            manifest = json.load(f)
        assert "dump_hash" not in manifest["textures"][0]


# ─────────────────────────────────────────────────────────────────────────
# Follow-up amendment (founder-directed after independent inspection):
# stale filenames on rebuild into an existing pack folder, mapped-mode
# dump_hash reuse from legacy records.
# ─────────────────────────────────────────────────────────────────────────


def test_rebuild_reports_stale_prefix_filename_and_deletes_nothing():
    with tempfile.TemporaryDirectory() as td:
        png_abs = os.path.join(td, "textures", "icon.png")
        _write_png(png_abs)
        # First build, standing in for a pre-correction build: the
        # record still ships, under its crop-dimension Azahar name.
        prefix_rec = {
            "id": "tex_0000",
            "source_file_path": "ui/icon.bflim",
            "parser_used": "bflim",
            "detected_format": "RGBA8",
            "width": CROP_W,
            "height": CROP_H,
            "dimensions_basis": "storage",
            "decoded_png_path": "textures/icon.png",
            "azahar_hash_cityhash64": "0123456789abcdef",
        }
        pack_dir, meta1 = build_pack(td, TITLE_ID, [prefix_rec],
                                     mode="azahar")
        stale_name = azahar_filename(
            CROP_W, CROP_H, 0x0123456789ABCDEF, "RGBA8")
        stale_path = os.path.join(pack_dir, stale_name)
        assert os.path.isfile(stale_path)
        assert meta1["stale_file_count"] == 0
        assert meta1["stale_files"] == []

        # Second build into the SAME directory, the record now in its
        # true legacy shape (no basis marker): it is excluded, so the
        # crop-dimension file from the first build is a stale leftover.
        # It must be reported by name and must still be on disk --
        # build_pack never silently deletes user files.
        legacy = dict(prefix_rec)
        del legacy["dimensions_basis"]
        pack_dir2, meta2 = build_pack(td, TITLE_ID, [legacy],
                                      mode="azahar")
        assert pack_dir2 == pack_dir
        assert meta2["legacy_dimensions_count"] == 1
        assert meta2["texture_count"] == 0
        assert meta2["stale_files"] == [stale_name]
        assert meta2["stale_file_count"] == 1
        assert stale_name in meta2["warning"]
        assert os.path.isfile(stale_path)


def test_mapped_pack_does_not_reuse_legacy_dump_hash():
    with tempfile.TemporaryDirectory() as td:
        png_abs = os.path.join(td, "textures", "icon.png")
        _write_png(png_abs)
        legacy = _legacy_record(png_abs, "textures/icon.png")
        # A dump_hash stamped before the correction (when import-dump
        # still matched on unverified dimensions) rides on the record.
        legacy["dump_hash"] = "abcdef0123456789"
        pack_dir, meta = build_pack(td, TITLE_ID, [legacy], mode="mapped")
        # The association must not be silently reused: the record is
        # excluded, no <dump_hash>.png is shipped, no mapping recorded.
        assert meta["legacy_dimensions_count"] == 1
        assert meta["texture_count"] == 0
        assert meta["mapped_count"] == 0
        assert "abcdef0123456789" not in meta["mappings"]
        assert not os.path.isfile(
            os.path.join(pack_dir, "abcdef0123456789.png"))
        assert "WARNING" in meta["warning"]
        assert "Re-extract" in meta["warning"]


def test_mapped_pack_still_ships_verified_record_with_dump_hash():
    # Positive control: the mapped-mode legacy exclusion must not
    # block a corrected record whose dimensions are verified.
    with tempfile.TemporaryDirectory() as td:
        png_abs = os.path.join(td, "textures", "icon.png")
        _write_png(png_abs)
        rec = _legacy_record(png_abs, "textures/icon.png")
        rec["width"], rec["height"] = STORAGE_W, STORAGE_H
        rec["crop_width"], rec["crop_height"] = CROP_W, CROP_H
        rec["dimensions_basis"] = "storage"
        rec["dump_hash"] = "abcdef0123456789"
        pack_dir, meta = build_pack(td, TITLE_ID, [rec], mode="mapped")
        assert meta["legacy_dimensions_count"] == 0
        assert meta["mapped_count"] == 1
        assert "abcdef0123456789" in meta["mappings"]
        assert os.path.isfile(
            os.path.join(pack_dir, "abcdef0123456789.png"))
