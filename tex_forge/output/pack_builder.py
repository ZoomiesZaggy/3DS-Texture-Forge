"""Custom-texture pack builder for Azahar/Citra.

Three modes:
  azahar  -- the manifest carries `azahar_hash_cityhash64` for each
             texture (computed offline at extract time: CityHash64 of
             the legacy decoded mip0 buffer). Output is a drop-in pack
             with `tex1_<W>x<H>_<HASH>_<code>_mip0.png` filenames; no
             emulator dump required.
  mapped  -- legacy import-dump path. If runtime-dumped hashes are
             available (`dump_hash` field), uses those to produce a
             working pack with `<hash>.png` filenames.
  staging -- organises extracted textures with human-readable names.
             Not directly usable as a drop-in texture pack -- the user
             can either re-extract with the current Forge (which
             populates azahar hashes automatically) or run import-dump.

Auto-detection (`mode="auto"`) picks azahar > mapped > staging based
on what's available in the manifest.

Legacy manifests: BFLIM/BCLIM records written before the D8 dimension
correction carry no dimensions_basis marker and their width / height
may be crop dimensions. In azahar and mapped modes such records are
excluded from the pack (never named, and never shipped under a
dump_hash association, on the strength of unverified dimensions) and
reported in pack_meta["legacy_dimensions_count"] plus an unmissable
pack warning. The manifest itself is never modified; re-extraction
is the repair.

Rebuilds into an existing pack folder never delete anything: files
already present that the current build did not generate (for example
a pre-correction crop-dimension name whose record is now excluded)
are reported by name in pack_meta["stale_files"] plus a pack warning,
because Azahar loads whatever the folder contains.

Pack folder structure follows the Azahar/Citra convention:
  load/textures/<title_id>/
    tex1_<W>x<H>_<HASH>_<code>_mip0.png   (azahar mode, drop-in)
    <hash>.png                            (mapped mode, drop-in)
    <readable_name>.png                   (staging mode, not drop-in)
    pack.json                             (azahar/mapped: minimal Azahar
                                           config pinning use_new_hash=false)
    forge_pack_meta.json                  (Forge's own audit metadata --
                                           mappings, counts, mode declaration)

The Azahar `pack.json` is deliberately minimal. `ReadConfig` requires an
`options` object (`skip_mipmap`, `flip_png_files`, `use_new_hash`) and a
`textures` object. A top-level `use_new_hash` is not read. Forge's verbose
metadata lives in `forge_pack_meta.json` so a large mappings dict never
lands in the file Azahar parses.

Optional `upscaled_dir` parameter: if provided, the pack ships PNGs
from that directory instead of the originals -- handy for shipping a
pack of upscaled (e.g. ESRGAN-processed) textures while reusing the
hash mapping the extraction already produced.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from typing import Any, Dict, List, Optional, Tuple

from tex_forge.output.manifest import is_legacy_crop_record
from tex_forge.textures.azahar_hash import (
    azahar_filename,
    is_available as cityhash_available,
    is_supported_format,
)

logger = logging.getLogger(__name__)


def build_pack(
    output_dir: str,
    title_id: str,
    manifest_textures: List[Dict[str, Any]],
    mode: str = "auto",
    upscaled_dir: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Build a texture pack folder.

    Args:
        output_dir: project output directory (contains textures/ and manifest.json)
        title_id: 16-char hex title ID
        manifest_textures: texture records from manifest.json
        mode: "auto" (default), "azahar", "mapped", or "staging".
        upscaled_dir: optional directory of upscaled PNGs to ship in
            place of the originals.

    Returns (pack_dir, pack_meta).
    """
    if mode == "auto":
        mode = _autodetect_mode(manifest_textures)

    pack_dir = os.path.join(output_dir, "load_pack", "load", "textures", title_id)
    os.makedirs(pack_dir, exist_ok=True)

    pack_meta: Dict[str, Any] = {
        "schema_version": 2,
        "title_id": title_id,
        "pack_mode": mode,
        "texture_count": 0,
        "mapped_count": 0,
        "unmapped_count": 0,
        "format_unsupported_count": 0,
        "hash_collision_count": 0,
        "missing_upscaled_count": 0,
        "legacy_dimensions_count": 0,
        "stale_file_count": 0,
        "stale_files": [],
        "upscaled_dir": upscaled_dir or "",
        "warning": None,
        "mappings": {},
    }

    proj_real = os.path.realpath(output_dir)
    upscaled_real = os.path.realpath(upscaled_dir) if upscaled_dir else None

    # Collision tracker: dest filename -> source tex_id that won
    seen_dest: Dict[str, str] = {}

    mapped = 0
    unmapped = 0
    copied = 0
    legacy_ids: List[str] = []

    for tex in manifest_textures:
        png_rel = tex.get("decoded_png_path", "")
        if not png_rel:
            continue

        png_abs = png_rel if os.path.isabs(png_rel) else os.path.join(output_dir, png_rel)
        if not os.path.isfile(png_abs):
            continue

        # Audit F048 -- defend against a tampered manifest pointing at a path
        # outside output_dir. Resolve symlinks, then verify the source PNG lies
        # under the project's realpath. Fail loud (IOError) rather than silently
        # skip: a tampered manifest is a security event the user must see.
        _png_real = os.path.realpath(png_abs)
        if os.path.commonpath([proj_real, _png_real]) != proj_real:
            raise IOError(
                f"pack_builder: manifest texture {tex.get('id', '<no-id>')!r} "
                f"decoded_png_path resolves to {_png_real!r}, which is outside "
                f"the project directory {proj_real!r}. Refusing to copy."
            )

        # Decide which source PNG actually gets copied. If upscaled_dir
        # was provided, look for a same-relative-path file there first;
        # fall back to a filename-only search; otherwise mark missing
        # and fall through to the original.
        src_png = png_abs
        if upscaled_real is not None:
            up_match = _resolve_upscaled(png_rel, upscaled_real)
            if up_match is None:
                pack_meta["missing_upscaled_count"] += 1
                logger.debug("No upscaled match for %s", png_rel)
            else:
                # Same F048 audit applies to the upscaled tree.
                _up_real = os.path.realpath(up_match)
                if os.path.commonpath([upscaled_real, _up_real]) != upscaled_real:
                    raise IOError(
                        f"pack_builder: upscaled candidate {_up_real!r} resolves "
                        f"outside upscaled_dir {upscaled_real!r}. Refusing to copy."
                    )
                src_png = up_match

        tex_id = tex.get("id", f"tex_{unmapped + mapped:04d}")
        dump_hash = tex.get("dump_hash", "")
        azahar_hash = tex.get("azahar_hash_cityhash64", "")
        fmt = tex.get("detected_format", "")
        w = tex.get("width", 0)
        h = tex.get("height", 0)

        dest_name: Optional[str] = None
        mapping_extras: Dict[str, Any] = {}

        if mode == "azahar":
            if is_legacy_crop_record(tex):
                # Pre-D8-correction BFLIM/BCLIM record: width / height
                # are unverified and may be crop dimensions, so an
                # Azahar filename built from them could silently name
                # the wrong surface. Exclude the record and surface
                # the problem in pack_meta["warning"] (printed by the
                # CLI and stored in forge_pack_meta.json). The source
                # manifest is never modified here; the repair is
                # re-extraction with the current Forge.
                pack_meta["legacy_dimensions_count"] += 1
                legacy_ids.append(tex_id)
                logger.warning(
                    "Skipping %s in Azahar pack: record predates the D8 "
                    "dimension correction and its dimensions are "
                    "unverified; re-extract to include it.", tex_id,
                )
                continue
            if not azahar_hash:
                # Record exists but has no offline hash. Skip rather than
                # silently fall through to a different filename scheme.
                continue
            if not is_supported_format(fmt):
                pack_meta["format_unsupported_count"] += 1
                logger.debug("Unsupported format %r for %s", fmt, tex_id)
                continue
            try:
                hash_int = int(azahar_hash, 16)
            except ValueError:
                logger.warning("Bad azahar_hash_cityhash64 %r on %s", azahar_hash, tex_id)
                continue
            dest_name = azahar_filename(w, h, hash_int, fmt)
            if dest_name is None:
                pack_meta["format_unsupported_count"] += 1
                continue
            mapping_extras = {
                "azahar_hash": azahar_hash,
                "format_code": fmt,
            }
        elif mode == "mapped":
            if is_legacy_crop_record(tex):
                # Same exclusion as azahar mode: a dump_hash stamped
                # onto a pre-correction record was matched against
                # unverified (possibly crop) dimensions, so the
                # association itself is unverified. Never silently
                # ship the texture under it; re-extraction plus a
                # fresh import-dump is the repair.
                pack_meta["legacy_dimensions_count"] += 1
                legacy_ids.append(tex_id)
                logger.warning(
                    "Skipping %s in mapped pack: record predates the "
                    "D8 dimension correction and its dump_hash "
                    "association rests on unverified dimensions; "
                    "re-extract to include it.", tex_id,
                )
                continue
            if not dump_hash:
                # No runtime hash for this texture; skip in mapped mode.
                continue
            dest_name = f"{dump_hash}.png"
            mapping_extras = {
                "source_id": tex_id,
                "source_file": tex.get("source_file_path", ""),
                "dimensions": f"{w}x{h}",
                "format": fmt or "unknown",
            }
        else:  # staging
            dest_name = _safe_filename(tex_id, tex)
            mapping_extras = {
                "pack_filename": dest_name,
                "source_file": tex.get("source_file_path", ""),
                "dimensions": f"{w}x{h}",
                "format": fmt or "unknown",
                "hash": "UNKNOWN -- needs runtime dump or re-extract with current Forge",
            }

        if dest_name is None:
            continue

        # Collision check -- two source textures mapping to the same
        # filename. First-write-wins.
        prior = seen_dest.get(dest_name)
        if prior is not None:
            pack_meta["hash_collision_count"] += 1
            logger.warning(
                "Pack filename collision on %s: keeping %s, skipping %s",
                dest_name, prior, tex_id,
            )
            continue

        dest_path = os.path.join(pack_dir, dest_name)
        try:
            shutil.copy2(src_png, dest_path)
        except Exception as e:
            logger.warning("Failed to copy %s -> %s: %s", src_png, dest_path, e)
            continue

        seen_dest[dest_name] = tex_id
        copied += 1
        if mode in ("azahar", "mapped"):
            mapped += 1
            key = azahar_hash if mode == "azahar" else dump_hash
            pack_meta["mappings"][key] = mapping_extras
        else:
            unmapped += 1
            pack_meta["mappings"][tex_id] = mapping_extras

    pack_meta["texture_count"] = copied
    pack_meta["mapped_count"] = mapped
    pack_meta["unmapped_count"] = unmapped

    # Rebuild hygiene: this build never deletes anything from the pack
    # folder, so a file left behind by an earlier build (for example a
    # pre-correction crop-dimension Azahar name whose record is now
    # excluded) would otherwise sit silently beside the new pack --
    # and Azahar loads whatever the folder contains. Report every
    # pre-existing file this run did not generate, by name.
    generated = set(seen_dest) | {"forge_pack_meta.json"}
    if mode in ("azahar", "mapped"):
        generated.add("pack.json")
    stale_files = sorted(
        name for name in os.listdir(pack_dir)
        if name not in generated
        and os.path.isfile(os.path.join(pack_dir, name))
    )
    pack_meta["stale_files"] = stale_files
    pack_meta["stale_file_count"] = len(stale_files)
    if stale_files:
        logger.warning(
            "Pack folder %s already contained %d file(s) not generated "
            "by this build, left untouched: %s",
            pack_dir, len(stale_files), ", ".join(stale_files),
        )

    mode_warning: Optional[str] = None
    if mode == "azahar":
        if not cityhash_available():
            mode_warning = (
                "Azahar pack built, but no CityHash64 backend was available "
                "at runtime. Check that tex_forge.textures._cityhash_pure is "
                "importable, or `pip install cityhash` for the native module."
            )
    elif mode == "mapped":
        mode_warning = None
    else:
        mode_warning = (
            "STAGING PACK: This pack does NOT contain runtime texture hashes "
            "and is not a drop-in for Azahar/Citra. Re-extract the ROM with "
            "current Forge to produce a drop-in pack -- no emulator dump "
            "needed. Alternatively, run the emulator's texture dumper and "
            "use 'import-dump' followed by build-pack with mode=mapped."
        )

    warning_parts: List[str] = []
    if legacy_ids:
        warning_parts.append(
            "WARNING: "
            f"{pack_meta['legacy_dimensions_count']} texture record(s) "
            f"({', '.join(legacy_ids)}) predate the D8 dimension "
            "correction: they carry no dimensions_basis marker, so "
            "their width/height are unverified and may be crop "
            "dimensions rather than storage dimensions. They were "
            "EXCLUDED from this pack rather than included on the "
            "strength of unverified dimensions. Re-extract the ROM "
            "with the current Forge to repair those records, then "
            "rebuild the pack."
        )
    if stale_files:
        warning_parts.append(
            "WARNING: "
            f"{len(stale_files)} file(s) already present in the pack "
            "folder were NOT generated by this build and were left "
            f"untouched: {', '.join(stale_files)}. They may be "
            "leftovers from an earlier build (for example "
            "pre-correction crop-dimension names whose records are "
            "now excluded), and Azahar will still load them. If they "
            "should not ship, delete or move them yourself, then "
            "rebuild the pack."
        )
    if mode_warning is not None:
        warning_parts.append(mode_warning)
    pack_meta["warning"] = "\n".join(warning_parts) if warning_parts else None

    # Forge's own audit metadata goes in forge_pack_meta.json -- NOT pack.json.
    # Azahar reads pack.json from the load folder as its texture-pack config;
    # a file there with Forge's schema (and a large per-texture mappings dict)
    # would either flip Azahar to the new hash (which our legacy CityHash64
    # filenames don't match) or, if big enough, crash it (azahar issue #1512).
    forge_meta_path = os.path.join(pack_dir, "forge_pack_meta.json")
    with open(forge_meta_path, "w", encoding="utf-8") as f:
        json.dump(pack_meta, f, indent=2)

    # ReadConfig reads options.skip_mipmap, options.flip_png_files, and
    # options.use_new_hash, then iterates textures. A missing key throws
    # inside Azahar instead of falling back. skip_mipmap is true because
    # Forge emits mip0 only. flip_png_files is true because Forge PNGs are
    # top-down, the same orientation as Azahar's own dumps.
    if mode in ("azahar", "mapped"):
        azahar_config = {
            "name": f"3DS Texture Forge pack {title_id}",
            "author": "3DS Texture Forge",
            "description": (
                "Extracted with 3DS Texture Forge. Filenames use the legacy "
                "hash (use_new_hash false)."
            ),
            "options": {
                "skip_mipmap": True,
                "flip_png_files": True,
                "use_new_hash": False,
            },
            "textures": {},
        }
        with open(os.path.join(pack_dir, "pack.json"), "w", encoding="utf-8") as f:
            json.dump(azahar_config, f, indent=2)
        pack_meta["azahar_pack_json"] = True

    logger.info(
        "Pack built: %s\n  mode=%s, total=%d, mapped=%d, unmapped=%d, "
        "format_unsupported=%d, collisions=%d, missing_upscaled=%d",
        pack_dir, mode, copied, mapped, unmapped,
        pack_meta["format_unsupported_count"],
        pack_meta["hash_collision_count"],
        pack_meta["missing_upscaled_count"],
    )
    return pack_dir, pack_meta


def _autodetect_mode(textures: List[Dict[str, Any]]) -> str:
    """Pick the best available mode given what the manifest carries."""
    has_azahar = any(t.get("azahar_hash_cityhash64") for t in textures)
    if has_azahar and cityhash_available():
        return "azahar"
    if any(t.get("dump_hash") for t in textures):
        return "mapped"
    return "staging"


def _resolve_upscaled(png_rel: str, upscaled_real: str) -> Optional[str]:
    """Look up a counterpart for `png_rel` (a path relative to the
    project's textures tree) inside the upscaled directory. Tries the
    same relative path first, then a filename-only search."""
    if not png_rel:
        return None
    rel_norm = png_rel.replace("\\", "/").lstrip("./")
    candidate = os.path.join(upscaled_real, rel_norm)
    if os.path.isfile(candidate):
        return candidate

    # Fallback: filename-only search. Walk once -- packs are small.
    target = os.path.basename(rel_norm)
    for root, _, files in os.walk(upscaled_real):
        if target in files:
            return os.path.join(root, target)
    return None


def _safe_filename(tex_id: str, tex: Dict[str, Any]) -> str:
    """Generate a filesystem-safe filename for staging mode."""
    w = tex.get("width", 0)
    h = tex.get("height", 0)
    fmt = tex.get("detected_format", "UNK")
    src = tex.get("source_file_path", "")
    base = os.path.splitext(os.path.basename(src))[0] if src else tex_id
    base = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in base)
    return f"{base}_{w}x{h}_{fmt}.png"
