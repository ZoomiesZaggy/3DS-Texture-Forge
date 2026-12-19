# ADR: Extraction filtering reevaluation, staged pipeline

Date: 2026-12-18 (Pacific). Status: implemented on branch
lab/extraction-pipeline-stages, not merged. Directive: Zag,
2026-12-18 19:42 PT, complete the architectural reevaluation before
merging the BCH filter patch. Authoritative status record:
reports/project-status.md. This copy lives in the repo at docs/extraction-filtering-adr.md.
The repo had no ADR convention before; this file starts one
(docs/ previously held only CODE_OVERVIEW.md and release-notes/).
The lab copy lives in zag-ops/texture-forge/reports/.

## Current coupling (what was wrong)

At baseline v2 (master 3ab2ebe), one code block in
tex_forge/pipeline/extractor.py, inside _handle_texture, coupled four
concerns:

1. It decoded a BCH texture (structural success).
2. It judged the decoded pixels with two heuristics (solid color from
   min and max, thin strip from a unique color count).
3. It treated a heuristic verdict as an extraction failure, writing
   to failures.json and incrementing textures_failed.
4. It dropped the texture entirely.

Consequences, all measured in reports/fail-triage.md: all 243
baseline "failures" across Captain Toad and Kirby Triple Deluxe were
this block, zero were parser or decoder errors. Legitimate solid
color and thin strip textures (normal maps, masks, decals) were
reported as failures and lost. The a3e1ecb fix made the heuristics
full frame, which fixed the sampling defect but kept the coupling,
and it still estimated the unique count above 1,000,000 pixels with a
deterministic strided sample, which is not evidence about the pixels
the stride skips.

Quality diagnostics had the same coupling in softer form: suspicious
flags were computed in the same per texture path and reported in the
same summary, easy to read as a defect count, when the suspicious
triage sample found 30 of 30 false positives and zero decode defects.

## Decision: five stages, separate counts

Complete extraction is the default. Every structurally valid decoded
texture is extracted. The pipeline is restructured into stages with
distinct outputs:

1. Structural validation. Parse, bounds, decode success. Only these
   are extraction failures: failures.json, summary textures_failed.
   Entry points: the existing no data or invalid dims check and the
   decode failure path in _handle_texture.
2. Classification. Descriptive tags over the decoded frame, computed
   in the new module tex_forge/pipeline/classify.py for every parser
   (the old heuristic only ran for BCH; the stage is about the
   texture, not the container). Tags: solid_color (full frame min
   equals max), thin_strip (aspect ratio over 8), low_color (exact
   unique count at most 3). Output: manifest record field
   "classification" ({tags, unique_colors, unique_colors_exact,
   is_solid}) and summary "classified_counts" by tag. Tags are
   metadata. They never fail and never remove anything.
3. Optional filtering. Off by default. ExtractOptions.exclude_tags
   names tags to exclude; CLI flags --exclude-solid,
   --exclude-thin-strip, --exclude-low-color on extract and batch;
   GUI backend passes exclude_tags through and defaults to none.
   Exclusions are recorded in the new filtered.json and counted as
   summary textures_filtered plus filtered_by_tag. Never failures.
4. Deduplication. Unchanged Deduper behavior; counted as
   textures_duplicate and textures_unique, and duplicate_of on
   records. Already separate; the ADR names it as its own stage.
5. Quality diagnostics. compute_quality_metrics, unchanged in this
   change. Suspicious flags stay a report: summary suspicious_outputs
   (historical name) with the new alias quality_diagnostics. They
   affect nothing else. Recalibrating the heuristics themselves is a
   separate queued decision and is not bundled here.

_handle_texture now returns an outcome string ("extracted",
"filtered", "failed") instead of a boolean, so the three countable
outcomes cannot be conflated by a caller.

## Exact unique counting, and the over 1,000,000 pixel risk

Zag's constraint: deterministic strided sampling is not conclusive
evidence that a texture contains only a few colors. The chosen design
is exact streaming counting with early exit, in
count_unique_colors_capped(pixels_u32, cap):

- The frame is scanned in contiguous chunks of 65,536 pixels. Each
  chunk is reduced with numpy unique and merged into a Python set
  holding at most cap + 1 entries.
- As soon as the set exceeds cap, the function returns cap + 1. That
  value means "more than cap, exact total not computed". It is
  conclusive for the only decision classification makes at that
  threshold (not low color), and no exact total is recorded in that
  case (manifest unique_colors_exact is false).
- If the scan completes, the returned count is exact and
  unique_colors_exact is true.
- No sampling of any kind remains in classification. The solid check
  is full frame min equals max, O(n), no sort.

Complexity: O(n) time worst case (a genuinely low color frame scans
in full; a typical textured frame exits after the first chunk),
O(cap + chunk) memory, independent of texture size. The old code
above 1,000,000 pixels was O(1,000,000) time with an unsound result;
the new code is faster in the common case and sound in all cases.

Regression proof: tests/test_extraction_stages.py builds an
8x131072 (1,048,576 pixel) strip whose even positions are one color
and whose odd positions cycle three more colors. A stride 2 sample
sees exactly 1 unique color; the exact scan reports over threshold,
no low_color tag, and the texture extracts.

## Schema changes and backward compatibility

Manifest records: one additive field, "classification", present on
every record that went through decode. list_only records and pre
decode raw dedup hits have no decoded frame and carry no
classification field; that absence is documented in make_record.
Schema version stays 2: the field is additive, all old fields are
unchanged, and build-pack, verify, report, and import-dump do not
read it (checked: they read decoded_png_path, hashes, quality, and
dimensions only).

Summary: additive fields textures_extracted (alias of
textures_decoded_ok), textures_filtered, filtered_by_tag,
classified_counts, quality_diagnostics (alias of
suspicious_outputs). No field is renamed or removed.
textures_decoded_ok and textures_failed keep their names; their
meaning narrows to the truth: decoded_ok is the extracted count and
failed is structural only. That meaning change is the point of the
reevaluation and is the one deliberate semantic break, called out
here and in the commit message. Baseline v2 comparisons must use the
stage fields, not the old failure meaning.

New file: filtered.json (count plus entries with id, source, parser,
format, dimensions, tags, excluded_by). Empty in every default run.

CLI and GUI: extract and batch gain three opt in flags, default off.
GUI gains no toggle in this change; it passes exclude_tags through
with a default of none, so GUI extraction is complete by default.
No existing flag changes meaning.

## Migration risks

- Downstream readers of failures.json (batch reporting, the GUI
  failure count, any external script) will see failure counts drop to
  structural only. That is intended and documented above; the counts
  were wrong before.
- Performance: classification adds a full frame min and max plus a
  capped unique scan per decoded texture. The unique scan exits after
  one chunk for almost all real textures. Real ROM re extraction is
  timed against baseline v2 and a slowdown over 10 percent on a
  representative title must be flagged, per the regression gates.
- Azahar mode: filtered textures never reach pack building from the
  manifest because they have no record. With filters off (default)
  pack contents are unchanged in membership; records gain the
  classification field only.

## Alternatives considered

- Keep the a3e1ecb fix as is (full frame heuristics, strided over
  1M pixels, rejection as failure). Rejected: keeps the coupling and
  the unsound sampling.
- Exact unique count with no cap (full numpy unique always).
  Rejected: O(n log n) sort and O(unique) memory on every texture
  for a threshold decision that only needs to know "at most 3 or
  more". The capped scan gives the same verdict with bounded memory.
- Sampling with the result labeled as an estimate. Rejected as the
  primary mechanism: an estimate must never drive filtering, and a
  label does not stop a count from being quoted as exact downstream.
  Exact with early exit is cheap enough that no estimate is needed.

## Acceptance criteria

- Full suite passes with no previously passing test failing; the
  only revised tests are the 5 named in the implementation report,
  each with its rationale in the test file or test docstring.
- Solid color and thin strip textures extract by default and are
  tagged; structural failures still fail; an enabled filter excludes
  and counts separately; dedup and quality counts stay separate.
- The over 1,000,000 pixel regression test proves the exact scan
  where a stride sample misclassifies.
- Real ROM validation against baseline v2: Captain Toad failures
  80 to structural only, Kirby Triple Deluxe failures 163 to
  structural only, extracted counts rise by the previously rejected
  amounts, NSMB2 unchanged as control, timings compared.
- Branch is presented as a validated release candidate proposal.
  No merge and no release in this run, per Zag's directive.
