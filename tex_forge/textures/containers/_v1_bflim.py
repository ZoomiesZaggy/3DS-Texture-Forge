"""BFLIM/BCLIM (Binary FLexible/CTR Layout IMage) parser for 3DS UI/2D textures.

BFLIM: footer at end with FLIM magic, imag section at footer+0x14
BCLIM: footer at end with CLIM magic, imag section at footer+0x14
Both share the same pixel format enum and decode logic.
"""

import logging
import math
from typing import Optional, Dict, Any
from tex_forge.core.binio import read_u16_le, read_u16_be

logger = logging.getLogger(__name__)

# BFLIM format mapping to PICA200 format IDs
# Reference: 3DS NW4C library, Switch Toolbox, Ohana3DS
BFLIM_FORMAT_MAP = {
    0x00: 0x07,  # L8
    0x01: 0x08,  # A8
    0x02: 0x09,  # LA4
    0x03: 0x05,  # LA8
    0x04: 0x06,  # HILO8
    0x05: 0x03,  # RGB565
    0x06: 0x01,  # RGB8
    0x07: 0x02,  # RGBA5551
    0x08: 0x04,  # RGBA4
    0x09: 0x00,  # RGBA8
    0x0A: 0x0C,  # ETC1
    0x0B: 0x0D,  # ETC1A4
    0x0C: 0x0A,  # L4
    0x0D: 0x08,  # A4 (mapped to A8, closest available)
    # Extended NW4C format IDs (used by newer Nintendo games)
    0x12: 0x0C,  # ETC1 (alternate ID)
    0x13: 0x0D,  # ETC1A4 (alternate ID)
}

# BPP for each BFLIM format (used to compute storage dimensions)
_BFLIM_BPP = {
    0x00: 8, 0x01: 8, 0x02: 8, 0x03: 16, 0x04: 16,
    0x05: 16, 0x06: 24, 0x07: 16, 0x08: 16, 0x09: 32,
    0x0A: 4, 0x0B: 8, 0x0C: 4, 0x0D: 4,
    0x12: 4, 0x13: 8,  # Extended ETC1/ETC1A4 IDs
}


def _next_pow2(v: int) -> int:
    """Round up to next power of 2."""
    if v <= 0:
        return 1
    v -= 1
    v |= v >> 1
    v |= v >> 2
    v |= v >> 4
    v |= v >> 8
    v |= v >> 16
    return v + 1


def is_bflim(data: bytes) -> bool:
    """Check if data is a BFLIM or BCLIM file. The header is at the END of the file."""
    if len(data) < 0x28:
        return False
    footer_offset = len(data) - 0x28
    magic = data[footer_offset:footer_offset + 4]
    return magic in (b'FLIM', b'CLIM')


def parse_bflim(data: bytes, source_path: str = "") -> Optional[Dict[str, Any]]:
    """
    Parse a BFLIM or BCLIM file.
    Returns dict with: format, width, height, data (raw pixel bytes)

    Footer layout (last 0x28 bytes), from pk3DS CLIMHeader / FLIMHeader
    (pack 1, not copied): magic, BOM, header fields, then `imag` at +0x14.
    FLIM stores format as a byte at imag+0x0E. CLIM stores format as a byte
    at imag+0x0C. A u32 read of that CLIM byte plus the next three bytes is
    how format 0x40192009 was logged (low byte 0x09, RGBA8).
    """
    if not is_bflim(data):
        return None

    try:
        footer_offset = len(data) - 0x28
        footer_magic = data[footer_offset:footer_offset + 4]
        is_bclim = (footer_magic == b'CLIM')

        # FLIM/CLIM header (at end of file)
        bom = read_u16_be(data, footer_offset + 4)

        is_le = (bom == 0xFFFE)
        read_u16 = read_u16_le if is_le else read_u16_be

        where = f" path={source_path}" if source_path else ""
        # imag usually sits at footer+0x14. Some files have one extra byte
        # in front of it: the four bytes at +0x14 are then 09 69 6d 61
        # ('\\tima'), and the real tag starts at +0x15. Search only inside
        # the footer window.
        imag_offset = footer_offset + 0x14
        if imag_offset + 4 > len(data):
            return None
        if data[imag_offset:imag_offset + 4] != b"imag":
            found = None
            scan_lo = footer_offset + 0x10
            scan_hi = len(data) - 4
            if scan_hi - scan_lo > 0x30:
                scan_lo = scan_hi - 0x30
            for search_off in range(max(scan_lo, 0), scan_hi + 1):
                if data[search_off:search_off + 4] == b"imag":
                    found = search_off
                    break
            snippet = data[footer_offset + 0x10:min(len(data), footer_offset + 0x28)]
            logger.warning(
                "imag not at footer+0x14 (got %r). magic=%r bom=%s "
                "footer+0x10=%s found=%s%s",
                data[imag_offset:imag_offset + 4],
                footer_magic,
                data[footer_offset + 4:footer_offset + 6].hex(),
                snippet.hex(),
                ("none" if found is None
                 else f"+0x{found - footer_offset:X}"),
                where,
            )
            if found is None:
                return None
            imag_offset = found

        # Need width, height, and the format byte. FLIM's format is at
        # imag+0x0E; CLIM's is at imag+0x0C. Both fit in 0x10 bytes.
        if imag_offset < 0 or imag_offset + 0x10 > len(data):
            logger.warning(
                "imag header truncated at 0x%X (file len %d)%s",
                imag_offset, len(data), where,
            )
            return None

        display_width = read_u16(data, imag_offset + 0x08)
        display_height = read_u16(data, imag_offset + 0x0A)
        if display_width <= 0 or display_height <= 0 or display_width > 4096 or display_height > 4096:
            logger.warning(
                "imag dimensions %sx%s rejected%s",
                display_width, display_height, where,
            )
            return None

        if is_bclim:
            bflim_format = data[imag_offset + 0x0C]
            swizzle = data[imag_offset + 0x0D]
        else:
            bflim_format = data[imag_offset + 0x0E]
            swizzle = data[imag_offset + 0x0F]

        # Map to PICA200 format
        pica_format = BFLIM_FORMAT_MAP.get(bflim_format)
        if pica_format is None:
            raw = data[imag_offset + 0x0C:imag_offset + 0x10]
            logger.warning(
                "BFLIM: unknown format 0x%02X (imag+0x0C bytes %s)%s",
                bflim_format, raw.hex(), where,
            )
            return None

        # Pixel data is at the start of the file, before the footer
        pixel_data = data[0:footer_offset]

        # Compute storage dimensions: texture memory is power-of-2 padded
        # The display dimensions may be non-pow2 but the stored data is pow2-aligned
        bpp = _BFLIM_BPP.get(bflim_format, 32)
        storage_width = _next_pow2(display_width) if display_width & (display_width - 1) else display_width
        storage_height = _next_pow2(display_height) if display_height & (display_height - 1) else display_height

        # Ensure minimum alignment to 8 (Morton tile size)
        if storage_width < 8:
            storage_width = 8
        if storage_height < 8:
            storage_height = 8

        # Verify: does the pixel data size match the storage dimensions?
        from tex_forge.textures._compat_decoder import calculate_texture_size
        expected_storage = calculate_texture_size(storage_width, storage_height, pica_format)
        expected_display = calculate_texture_size(display_width, display_height, pica_format)

        if expected_storage > 0 and len(pixel_data) >= expected_storage:
            # Use storage dimensions for decoding, will crop later
            decode_width = storage_width
            decode_height = storage_height
        elif expected_display > 0 and len(pixel_data) >= expected_display:
            # Display dims work directly
            decode_width = display_width
            decode_height = display_height
        else:
            # Try storage dims anyway (may be slightly off)
            decode_width = storage_width
            decode_height = storage_height

        fmt_label = "BCLIM" if is_bclim else "BFLIM"
        logger.info(
            f"{fmt_label}: display={display_width}x{display_height} "
            f"storage={storage_width}x{storage_height} "
            f"format=0x{bflim_format:02X}->PICA 0x{pica_format:X} "
            f"swizzle=0x{swizzle:02X} data={len(pixel_data)}"
        )

        return {
            'format': pica_format,
            'width': decode_width,
            'height': decode_height,
            'display_width': display_width,
            'display_height': display_height,
            'data': pixel_data,
            'name': '',
            'bflim_format': bflim_format,
            'swizzle': swizzle,
        }

    except Exception as e:
        logger.warning(f"Error parsing BFLIM: {e}")
        return None
