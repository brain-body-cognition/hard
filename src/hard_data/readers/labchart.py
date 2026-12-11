# Borrowed from HARP harp_adapters/labchart.py (MIT).
"""Optional LabChart (.adicht) helper backed by adichtion with v27 comment support."""

from __future__ import annotations

from pathlib import Path

from importlib.metadata import version, PackageNotFoundError

_PATCHED = False


def install_event_manager_patch() -> None:
    """Handle LabChart v27 Event-Manager 16-byte GUID flag (0x4000) in adichtion.

    adichtion 1.1.0 assumes a 4-byte zero header before (comment_id, channel, tick).
    In LabChart v27 PowerLab recordings with parallel-port or Event-Manager triggers,
    flag 0x4000 in the upper 16 bits precedes a 16-byte GUID; skipping those 16 bytes
    keeps sequential comment parsing aligned across all blocks.
    """
    global _PATCHED
    if _PATCHED:
        return
    try:
        if version("adichtion") not in {"1.1.0","1.2.0"}:
            raise RuntimeError("LabChart comment compatibility patch is verified for adichtion 1.1.0 and 1.2.0 only")
        import adichtion.chartdata as _cd
        from adichtion.model import BlockInfo, Comment
    except (ImportError, PackageNotFoundError) as exc:
        raise ImportError(
            "Reading .adicht files requires adichtion (install the [labchart] extra)"
        ) from exc

    def _patched_parse_block_list_at(cursor, record):
        n = cursor.counted("block list")
        blocks = []
        comments = []
        tick0 = 0
        for _ in range(n):
            _three, bt, flags, _x, ncom = cursor._unpack("<iiihh")
            if not (0 <= bt <= _cd.BLOCK_TICKS and 0 <= ncom <= 100000):
                raise _cd.ChartDataError(f"block entry malformed in record {record.index}")
            for _k in range(ncom):
                _ctype, _z_lo, z_hi = cursor._unpack("<iHH")
                if z_hi & 0x4000:
                    cursor.raw(16)
                cid, ch, tick = cursor._unpack("<ihh")
                comments.append(
                    Comment(
                        id=cid,
                        record_index=record.index,
                        channel=ch,
                        tick=tick0 + (tick & 0xFFFF),
                        text=cursor.tagged("comment"),
                    )
                )
            blocks.append(BlockInfo(ticks=bt, flags=flags, n_comments=ncom))
            tick0 += bt
        if tick0 != record.ticks:
            raise _cd.ChartDataError(f"record {record.index}: tick mismatch {tick0} != {record.ticks}")
        return blocks, comments

    _cd._parse_block_list_at = _patched_parse_block_list_at
    _PATCHED = True


def read_adicht(path: Path | str, **kwargs):
    """Open a binary LabChart .adicht file via adichtion with the v27 comment patch active."""
    install_event_manager_patch()
    from adichtion import AdichtFile

    return AdichtFile(Path(path), **kwargs)

