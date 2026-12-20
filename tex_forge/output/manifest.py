"""Strict manifest schema -- one record per texture.

The manifest is consumed by:
  - report subcommand    -> render breakdowns / quality summary
  - build-pack subcommand -> produce Azahar/Citra texture packs
  - import-dump subcommand -> match manifest rows to runtime hashes
  - third-party tools  -> any consumer that reads manifest.json

Schema version 2 (matches v1's output.py):
    schema_version: 2
    title_id, game_title, rom_file, texture_count, textures: [TextureRecord]

Dimension semantics (D8 correction):
    width / height are always the STORAGE dimensions: the power-of-2
    surface the texture is uploaded from, and the surface the Azahar
    lookup hash is computed over. When a BFLIM/BCLIM texture's visible
    image is a smaller region inside that surface, crop_width /
    crop_height carry the visible (display) size and the written PNG
    contains exactly that visible region. Records written by the
    corrected extractor carry dimensions_basis="storage". Records from
    a cropping parser (BFLIM/BCLIM) WITHOUT that marker predate the
    correction: their width / height may be crop dimensions and must
    not be trusted as storage dimensions (see is_legacy_crop_record).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# Value stamped into dimensions_basis by the corrected extractor. Its
# presence is the only proof that a record's width / height are
# verified storage dimensions; see is_legacy_crop_record.
DIMENSIONS_BASIS_STORAGE = "storage"

# Parser families whose records can carry a visible-region crop. Only
# these can have been written with crop dimensions in width / height
# by pre-correction code, so only these need the legacy check.
_CROP_PARSER_NAMES = frozenset({"bflim", "bclim"})
_CROP_SOURCE_SUFFIXES = (".bflim", ".bclim")


def cropped_display_size(rec: Dict[str, Any]) -> Optional[tuple]:
    """(crop_width, crop_height) when the record's PNG shows a visible
    region smaller than the storage surface, else None. Presentation
    code uses this so storage and display dimensions are only
    distinguished when a real distinction exists."""
    cw = rec.get("crop_width") or 0
    ch = rec.get("crop_height") or 0
    if cw and ch and (cw != rec.get("width") or ch != rec.get("height")):
        return (cw, ch)
    return None


def dimensions_verified_storage(rec: Dict[str, Any]) -> bool:
    """True when the record carries the basis marker proving its
    width / height are storage dimensions."""
    return rec.get("dimensions_basis") == DIMENSIONS_BASIS_STORAGE


def is_legacy_crop_record(rec: Dict[str, Any]) -> bool:
    """True for a BFLIM/BCLIM record written before the D8 correction.

    Such records have no dimensions_basis marker and their width /
    height may be the visible crop size rather than the storage size,
    so Azahar-facing consumers must not silently use those dimensions
    as verified storage dimensions. Detection is read-only: legacy
    manifests are never rewritten by this check. Records from parsers
    that never crop are unaffected (their dimensions were never
    ambiguous), and corrected records carry the marker.
    """
    if dimensions_verified_storage(rec):
        return False
    parser = (rec.get("parser_used") or "").strip().lower()
    if parser in _CROP_PARSER_NAMES:
        return True
    source = (rec.get("source_file_path") or "").lower()
    return source.endswith(_CROP_SOURCE_SUFFIXES)


# ─────────────────────────────────────────────────────────────────────────────
# Record builder (mirrors v1's make_texture_record signature exactly)
# ─────────────────────────────────────────────────────────────────────────────

def make_record(
    *,
    tex_id: str,
    source_rom: str = "",
    source_container_chain: str = "",
    source_file_path: str = "",
    source_offset: int = 0,
    detected_format: str = "",
    width: int = 0,
    height: int = 0,
    crop_width: int = 0,
    crop_height: int = 0,
    dimensions_basis: str = "",
    mip_count: int = 1,
    raw_data_size: int = 0,
    decoded_png_path: str = "",
    confidence: str = "high",
    parser_used: str = "",
    notes: str = "",
    sha1_rgba: str = "",
    sha1_source_blob: str = "",
    quality: Optional[Dict[str, Any]] = None,
    failed_reason: str = "",
    content_hash: str = "",
    raw_data_hash_xxh64: str = "",
    azahar_hash_cityhash64: str = "",
    duplicate_of: str = "",
    source_content: str = "",
    raw_dump_path: str = "",
    classification: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    rec: Dict[str, Any] = {
        "id": tex_id,
        "source_rom": source_rom,
        "source_container_chain": source_container_chain,
        "source_file_path": source_file_path,
        "source_offset": source_offset,
        "detected_format": detected_format,
        "width": width,
        "height": height,
        "mip_count": mip_count,
        "raw_data_size": raw_data_size,
        "decoded_png_path": decoded_png_path,
        "confidence": confidence,
        "parser_used": parser_used,
        "notes": notes,
        "sha1_rgba": sha1_rgba,
        "sha1_source_blob": sha1_source_blob,
        "failed_reason": failed_reason,
    }
    if crop_width and crop_height:
        # Visible (display) region inside the storage surface. Only
        # present when the parser reported a crop; width / height
        # above stay the storage dimensions regardless.
        rec["crop_width"] = crop_width
        rec["crop_height"] = crop_height
    if dimensions_basis:
        # Proof that width / height are verified storage dimensions.
        # Absent on pre-correction records; see is_legacy_crop_record.
        rec["dimensions_basis"] = dimensions_basis
    if content_hash:
        rec["content_hash"] = content_hash
    if raw_data_hash_xxh64:
        rec["raw_data_hash_xxh64"] = raw_data_hash_xxh64
    if azahar_hash_cityhash64:
        rec["azahar_hash_cityhash64"] = azahar_hash_cityhash64
    if duplicate_of:
        rec["duplicate_of"] = duplicate_of
    if source_content:
        rec["source_content"] = source_content
    if raw_dump_path:
        rec["raw_dump_path"] = raw_dump_path
    if quality:
        rec["quality"] = quality
    if classification is not None:
        # Stage 2 classification tags (solid_color, thin_strip,
        # low_color). Descriptive metadata only; see
        # tex_forge/pipeline/classify.py. Present on every record that
        # went through decode; absent on list_only and raw dedup hits,
        # which were never decoded in this run.
        rec["classification"] = classification
    return rec


# ─────────────────────────────────────────────────────────────────────────────
# Writers
# ─────────────────────────────────────────────────────────────────────────────

def write_manifest(
    output_dir: str,
    records: List[Dict[str, Any]],
    *,
    rom_file: str,
    title_id: str,
    game_title: str,
    summary: Optional[Dict[str, Any]] = None,
    container_chain: str = "",
) -> str:
    payload = {
        "schema_version": 2,
        "title_id": title_id,
        "game_title": game_title,
        "rom_file": os.path.basename(rom_file),
        "container_chain": container_chain,
        "texture_count": len(records),
        "textures": records,
    }
    if summary:
        payload["summary"] = summary

    path = os.path.join(output_dir, "manifest.json")
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    logger.info("Wrote manifest.json (%d textures)", len(records))
    return path


def write_failures(output_dir: str, failures: List[Dict[str, Any]]) -> str:
    path = os.path.join(output_dir, "failures.json")
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"count": len(failures), "failures": failures}, f, indent=2)
    return path


def write_filtered(output_dir: str, filtered: List[Dict[str, Any]]) -> str:
    """Write filtered.json: textures excluded by an explicitly enabled
    optional filter (stage 3). This is a separate file and a separate
    count from failures.json on purpose: a filtered texture decoded
    fine and is not a failure. Empty when no filter is enabled, which
    is the default."""
    path = os.path.join(output_dir, "filtered.json")
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"count": len(filtered), "filtered": filtered}, f, indent=2)
    return path


def write_unknowns(output_dir: str, unknowns: List[Dict[str, Any]]) -> str:
    path = os.path.join(output_dir, "unknown_files.json")
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"count": len(unknowns), "files": unknowns}, f, indent=2)
    return path


def write_summary(output_dir: str, summary: Dict[str, Any]) -> str:
    path = os.path.join(output_dir, "summary.json")
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return path


# ─────────────────────────────────────────────────────────────────────────────
# SHA-1 helpers (used by record building and dedup integrity audits)
# ─────────────────────────────────────────────────────────────────────────────

def sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def sha1_rgba(rgba) -> str:
    """SHA-1 of a numpy RGBA array's tobytes() representation."""
    return hashlib.sha1(rgba.tobytes()).hexdigest()
