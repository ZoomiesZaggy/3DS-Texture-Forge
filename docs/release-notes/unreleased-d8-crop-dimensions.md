# Unreleased: D8 crop-dimension correction (BFLIM/BCLIM)

Status: on branch lab/d8-crop-dims (PR #19), not yet in a release.

## What changed

For BFLIM/BCLIM textures whose visible image is smaller than their
power-of-2 storage surface, manifest width / height are now the
STORAGE dimensions: the surface the Azahar lookup hash is computed
over, and the dimensions Azahar itself uses in dump filenames. The
visible size is recorded separately as crop_width / crop_height, and
the written PNG still contains exactly the visible region. Every
record written by the corrected extractor carries
dimensions_basis: "storage" as proof of which meaning its dimensions
have. filtered.json, dump-raw names, normal-mode filenames, build-pack
Azahar names and import-dump matching all follow the same rule, and
the contact sheet and GUI sample panel show both sizes when a texture
is cropped.

Before this correction, decoded records and the names derived from
them carried the cropped dimensions, which disagreed with the hash and
could never match an Azahar dump name for the same texture.

## Evidence level (read this before trusting a pack)

The corrected names satisfy Azahar's filename FORM at source level:
the naming rule was checked against Azahar's dump naming and pack
lookup code, and the hash inputs are unchanged. Replacement BEHAVIOUR
in a running emulator is NOT verified by this change or by its
synthetic tests. In particular, whether Azahar accepts a crop-sized
PNG as the replacement image for a storage-sized surface is an open
question that only an in-emulator round trip can answer. Do not treat
a pack built from cropped textures as emulator-verified.

A related question stays open as a unified 3.0 baseline item: whether
Studio and Classic pack routes agree on which pixels (visible crop or
full storage surface) a pack should ship. This change preserves the
existing Classic behaviour (PNG pixels are the visible crop) and does
not settle that question.

## If you extracted games with an older build

Old manifests are NOT migrated and are never rewritten in place: a
pre-correction record does not contain the storage size, so nothing
can reconstruct it from the manifest alone. Instead:

- build-pack (Azahar mode) EXCLUDES pre-correction BFLIM/BCLIM
  records and prints a warning naming them, rather than building
  filenames from their unverified dimensions.
- import-dump EXCLUDES the same records from dump matching and
  reports them in import_dump_report.json, rather than risk stamping
  a runtime hash onto the wrong texture.
- To repair an old extraction, re-extract the ROM with the corrected
  Forge, then rebuild the pack or re-run import-dump. Your existing
  files are left exactly as they are until you choose to re-extract.
