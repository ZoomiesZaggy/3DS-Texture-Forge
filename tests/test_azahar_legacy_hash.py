"""Legacy Azahar hash (use_new_hash false) against an independent buffer.

The production helper and the reference below do not call each other.
The reference untile is a straight 8x8 Morton loop over MORTON_TABLE.
The ETC1A4 pixel is computed from the Khronos individual-mode fields
(4-bit base expanded by *17, modifier +2 for index 0, table 0), not by
calling the production hash. CityHash64 of that buffer is locked to a
literal so a shared drift fails the test.

These fixtures are synthetic. They are not an in-emulator round trip
and not a real-ROM extraction.
"""

from __future__ import annotations

import numpy as np

from tex_forge.textures.azahar_hash import (
    azahar_filename,
    azahar_hash_hex,
    legacy_azahar_hash_hex,
    legacy_hash_bytes,
)
from tex_forge.textures.decoder import decode
from tex_forge.textures.formats import PicaFormat
from tex_forge.textures.morton import MORTON_TABLE

# Locked after CityHash64 of the independent reference buffer.
# Synthetic only: not an emulator round trip.
_RGBA8_HASH = "F1DCF21185398D2B"
_ETC1A4_HASH = "F49693BDD70E245B"


def _ref_unswizzle(data: bytes, width: int, height: int, bpp: int) -> bytes:
    """Top-down linear bytes. Independent of scatter_map."""
    tiles_x = width // 8
    tiles_y = height // 8
    top = bytearray(width * height * bpp)
    for ty in range(tiles_y):
        for tx in range(tiles_x):
            base = (ty * tiles_x + tx) * 64 * bpp
            for ly in range(8):
                for lx in range(8):
                    seq = MORTON_TABLE[ly * 8 + lx]
                    src = base + seq * bpp
                    dst = ((ty * 8 + ly) * width + (tx * 8 + lx)) * bpp
                    top[dst:dst + bpp] = data[src:src + bpp]
    return bytes(top)


def _flip_rows(buf: bytes, width: int, height: int, bpp: int) -> bytes:
    stride = width * bpp
    return b"".join(
        buf[y * stride:(y + 1) * stride] for y in range(height - 1, -1, -1)
    )


def _ref_raw_bottom_up(data: bytes, width: int, height: int, bpp: int) -> bytes:
    return _flip_rows(_ref_unswizzle(data, width, height, bpp), width, height, bpp)


def test_rgba8_legacy_buffer_is_raw_bytes_bottom_up():
    """Color formats are not channel-swapped. Pixel (0, 0) lands on the last row."""
    data = bytearray(8 * 8 * 4)
    data[0:4] = b"\xAA\xBB\xCC\xDD"  # sequential index 0 is GPU pixel (0, 0)
    data = bytes(data)
    ref = _ref_raw_bottom_up(data, 8, 8, 4)
    got = legacy_hash_bytes(data, 8, 8, int(PicaFormat.RGBA8))
    assert got == ref
    stride = 8 * 4
    assert got[-stride:-stride + 4] == b"\xAA\xBB\xCC\xDD"
    assert got[:4] == b"\x00\x00\x00\x00"
    # Not the preview order R,G,B,A and not the raw tiled upload.
    assert got[-stride:-stride + 4] != b"\xDD\xCC\xBB\xAA"
    digest = azahar_hash_hex(ref)
    assert legacy_azahar_hash_hex(data, 8, 8, int(PicaFormat.RGBA8)) == digest
    assert digest == _RGBA8_HASH
    assert digest != azahar_hash_hex(data)
    assert azahar_filename(8, 8, int(digest, 16), "RGBA8") == (
        f"tex1_8x8_{digest}_0_mip0.png"
    )


def test_two_tile_rows_flip_puts_bottom_tile_first():
    """8x16: the top tile's marked pixel is on the last row of the hash buffer."""
    data = bytearray(16 * 64 * 4)  # two 8x8 tiles, 8 wide, 16 tall
    data[0:4] = b"\x11\x22\x33\x44"
    data = bytes(data)
    ref = _ref_raw_bottom_up(data, 8, 16, 4)
    got = legacy_hash_bytes(data, 8, 16, int(PicaFormat.RGBA8))
    assert got == ref
    stride = 8 * 4
    assert got[-stride:-stride + 4] == b"\x11\x22\x33\x44"
    assert got[:4] != b"\x11\x22\x33\x44"


def test_rgb565_legacy_keeps_packed_u16():
    data = bytearray(8 * 8 * 2)
    data[0:2] = b"\x12\x34"
    data = bytes(data)
    ref = _ref_raw_bottom_up(data, 8, 8, 2)
    got = legacy_hash_bytes(data, 8, 8, int(PicaFormat.RGB565))
    assert got == ref
    assert len(got) == 8 * 8 * 2
    assert got[-16:-14] == b"\x12\x34"


def test_a8_legacy_rgb_is_zero_not_preview_white():
    data = bytearray(64)
    data[0] = 0x80
    data = bytes(data)
    top = _ref_unswizzle(data, 8, 8, 1)
    expanded = bytearray()
    for b in top:
        expanded.extend((0, 0, 0, b))
    ref = _flip_rows(bytes(expanded), 8, 8, 4)
    got = legacy_hash_bytes(data, 8, 8, int(PicaFormat.A8))
    assert got == ref
    assert got[-32:-28] == b"\x00\x00\x00\x80"
    preview = decode(data, 8, 8, int(PicaFormat.A8))
    assert tuple(preview[0, 0]) == (255, 255, 255, 0x80)
    assert bytes(preview[0, 0]) != got[-32:-28]


def test_rg8_legacy_swaps_channels_and_zeros_blue():
    data = bytearray(64 * 2)
    data[0:2] = b"\x11\x22"
    data = bytes(data)
    top = _ref_unswizzle(data, 8, 8, 2)
    expanded = bytearray()
    for i in range(0, len(top), 2):
        expanded.extend((top[i + 1], top[i], 0, 255))
    ref = _flip_rows(bytes(expanded), 8, 8, 4)
    got = legacy_hash_bytes(data, 8, 8, int(PicaFormat.HILO8))
    assert got == ref
    assert got[-32:-28] == b"\x22\x11\x00\xFF"


def test_etc1a4_legacy_is_vertical_flip_of_decoded_rgba():
    """One hand-computed pixel, then the hash buffer is that image upside down.

    Individual mode, diff=0, flip=0, both tables 0, all pixel indices 0,
    every base nibble 8. 4-bit 8 expands to 0x88, index 0 adds the small
    modifier of table 0, which is +2, so RGB is 0x8A. Alpha nibble 0xF at
    column-major index 0 expands to 0xFF.
    """
    # alpha u64 = 0xF, color u64 = 0x88888800 << 32
    block = bytes.fromhex("0F00000000000000" "0000000000888888")
    assert len(block) == 16
    data = block + bytes(16 * 3)
    rgba = decode(data, 8, 8, int(PicaFormat.ETC1A4))
    assert rgba is not None
    assert tuple(int(x) for x in rgba[0, 0]) == (0x8A, 0x8A, 0x8A, 0xFF)
    flipped = np.ascontiguousarray(rgba[::-1]).tobytes()
    got = legacy_hash_bytes(data, 8, 8, int(PicaFormat.ETC1A4))
    assert got == flipped
    digest = azahar_hash_hex(flipped)
    assert legacy_azahar_hash_hex(data, 8, 8, int(PicaFormat.ETC1A4)) == digest
    assert digest == _ETC1A4_HASH
    assert digest != azahar_hash_hex(data)
    assert azahar_filename(8, 8, int(digest, 16), "ETC1A4") == (
        f"tex1_8x8_{digest}_13_mip0.png"
    )


def test_trailing_mip_bytes_are_not_hashed():
    base = bytes((i * 9) & 0xFF for i in range(256))
    longer = base + b"\xFF" * 400
    assert legacy_azahar_hash_hex(base, 8, 8, int(PicaFormat.RGBA8)) == (
        legacy_azahar_hash_hex(longer, 8, 8, int(PicaFormat.RGBA8))
    )


def test_malformed_inputs_return_none():
    full = bytes(256)
    assert legacy_hash_bytes(b"", 8, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full[:10], 8, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full, 7, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full, 0, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full, -8, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full, 8, 8, 0xFF) is None
    assert legacy_hash_bytes(full, 10**7, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(None, 8, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_hash_bytes(full, True, 8, int(PicaFormat.RGBA8)) is None
    assert legacy_azahar_hash_hex(b"\x00" * 100, 8, 8, int(PicaFormat.RGBA8)) is None
    # Garbage that is long enough but not a real texture still returns a hash
    # (every byte string of the right length is a valid surface). It must not raise.
    assert legacy_hash_bytes(bytes(range(256)), 8, 8, int(PicaFormat.RGBA8)) is not None

