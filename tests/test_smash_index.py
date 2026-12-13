"""Smash dt/ls virtual indexes must match the slots appended to the file list.

SSB4 logged 'RomFS file index N out of range' on dt_smash_*.bch. The RomFS
parser's own list was never extended. smash_virtual_entries appends to a
copy and used to key the dict by the ls row number, which skips rows, so
the enumerate index of a virtual name was not in the dict and fell through
to read_file_by_index past the parser's length.

This fixture is synthetic. It is not an SSB4 ROM.
"""

import struct

from tex_forge.archives.smash_dt import LS_MAGIC
from tex_forge.pipeline.adapters import smash_virtual_entries


def _ls(*rows: tuple[int, int, int]) -> bytes:
    body = b"".join(struct.pack("<III", h, off, sz) for h, off, sz in rows)
    return LS_MAGIC + struct.pack("<I", len(rows)) + body


def test_skipped_ls_rows_use_append_index_not_row_number():
    # Row 0 is dropped (comp_sz < 100). Rows 1 and 2 are kept.
    # dt image: two zlib headers at offsets 0 and 200.
    dt = b"\x78\x9c" + b"\x00" * 198 + b"\x78\xda" + b"\x00" * 198
    ls = _ls(
        (0x11111111, 0, 10),
        (0xAAAA0001, 0, 200),
        (0xBBBB0002, 200, 200),
    )
    blob = ls + b"\x00" * (1000 - len(ls)) + dt
    files = [("ls", 0, len(ls)), ("dt", 1000, len(dt))]
    virtual = smash_virtual_entries(files, blob)
    assert virtual is not None
    assert set(virtual) == {2, 3}
    assert files[2][0] == "dt_smash_AAAA0001.bch"
    assert files[3][0] == "dt_smash_BBBB0002.bch"
    assert virtual[2][1:] == (0, 200)
    assert virtual[3][1:] == (200, 200)
    # The old key (len_before + ls row) for the second keep was 2+2=4,
    # which is past the appended list and past the parser's file table.
    assert 4 not in virtual
