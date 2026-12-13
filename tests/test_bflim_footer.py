"""BFLIM / BCLIM footer fixtures.

Observed on Pokemon X (log only, no ROM bytes in this repo):
  Expected 'imag' section, got b'\\tima'
  BFLIM: unknown format 0x40192009

Documented (pk3DS CLIMHeader / FLIMHeader, sequential pack 1):
  The last 0x28 bytes start with CLIM or FLIM. `imag` is at +0x14.
  FLIM format is a byte at imag+0x0E. CLIM format is a byte at imag+0x0C.

0x40192009 as a little-endian u32 is the four bytes 09 20 19 40. That is
format byte 0x09 (RGBA8) plus the next three bytes, which is what a u32
read of the CLIM format byte produces.

b'\\tima' is 09 69 6d 61: 0x09 followed by the first three bytes of `imag`,
so the tag starts one byte later than +0x14.

These fixtures are synthetic.
"""

from tex_forge.textures.containers._v1_bflim import parse_bflim


def _file(footer: bytes, pixels: int = 256) -> bytes:
    assert len(footer) == 0x28
    return b"\x00" * pixels + footer


def test_flim_format_byte_at_imag_plus_0x0e():
    # Hex of the footer, offsets from the FLIM magic:
    # 00 FLIM  04 BOM FF FE  06 header 14 00  08 version 0
    # 0C file size ignored  10 count 1  14 imag  18 block 0x10
    # 1C width 8  1E height 8  20 align 0x80  22 format 0x09  23 swizzle 0
    footer = bytearray(0x28)
    footer[0:4] = b"FLIM"
    footer[4:6] = b"\xFF\xFE"
    footer[6:8] = b"\x14\x00"
    footer[0x10:0x14] = b"\x01\x00\x00\x00"
    footer[0x14:0x18] = b"imag"
    footer[0x18:0x1C] = b"\x10\x00\x00\x00"
    footer[0x1C:0x1E] = b"\x08\x00"
    footer[0x1E:0x20] = b"\x08\x00"
    footer[0x20:0x22] = b"\x80\x00"
    footer[0x22] = 0x09
    got = parse_bflim(_file(bytes(footer)), "ui/flim.bin")
    assert got is not None
    assert got["format"] == 0x00  # PICA RGBA8
    assert (got["width"], got["height"]) == (8, 8)


def test_clim_format_byte_is_not_the_u32_40192009():
    # imag+0x0C bytes 09 20 19 40. A u32 read is 0x40192009. The format
    # byte is 0x09.
    footer = bytearray(0x28)
    footer[0:4] = b"CLIM"
    footer[4:6] = b"\xFF\xFE"
    footer[6:10] = b"\x14\x00\x00\x00"
    footer[0x0A:0x0C] = b"\x03\x03"
    footer[0x10:0x14] = b"\x01\x00\x00\x00"
    footer[0x14:0x18] = b"imag"
    footer[0x18:0x1C] = b"\x10\x00\x00\x00"
    footer[0x1C:0x1E] = b"\x08\x00"
    footer[0x1E:0x20] = b"\x08\x00"
    footer[0x20:0x24] = bytes.fromhex("09201940")
    assert int.from_bytes(footer[0x20:0x24], "little") == 0x40192009
    got = parse_bflim(_file(bytes(footer)), "ui/clim.bin")
    assert got is not None
    assert got["bflim_format"] == 0x09
    assert got["format"] == 0x00


def test_clim_imag_one_byte_late_matches_tima_log():
    # Bytes at +0x14 are 09 69 6d 61, which repr as b'\\tima'.
    # `imag` itself starts at +0x15. Format byte 0x09 is at that imag+0x0C.
    footer = bytearray(0x28)
    footer[0:4] = b"CLIM"
    footer[4:6] = b"\xFF\xFE"
    footer[6:10] = b"\x14\x00\x00\x00"
    footer[0x10:0x14] = b"\x01\x00\x00\x00"
    footer[0x14:0x19] = b"\x09imag"
    assert bytes(footer[0x14:0x18]) == b"\tima"
    footer[0x19:0x1D] = b"\x10\x00\x00\x00"
    footer[0x1D:0x1F] = b"\x08\x00"
    footer[0x1F:0x21] = b"\x08\x00"
    footer[0x21] = 0x09
    got = parse_bflim(_file(bytes(footer)), "a/0/9/7")
    assert got is not None
    assert got["bflim_format"] == 0x09
    assert (got["display_width"], got["display_height"]) == (8, 8)
