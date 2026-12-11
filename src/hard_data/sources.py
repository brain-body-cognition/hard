"""Source registration and reproducible asset identities for archive adapters."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re

def canonical_json(value, *, default=None):
    """Canonical JSON for source identities and provenance keys."""
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),
                      allow_nan=False,default=default)

def stable_id(kind,*parts,separator=":"):
    """Opaque deterministic identifier from an explicitly scoped native identity.

    The caller supplies the native namespace/version/record components. A
    matching string across datasets or versions does not establish identity.
    """
    if separator not in (":","-"):
        raise ValueError("separator must be ':' or '-'")
    if not kind or not parts:
        raise ValueError("Identity requires kind and scoped parts")
    return kind+separator+hashlib.sha256(canonical_json(parts).encode("utf8")).hexdigest()[:32]

def file_sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk:=f.read(1<<20):
            h.update(chunk)
    return h.hexdigest()

def file_receipt(path, *, relative_to=None):
    p=Path(path)
    name=p.relative_to(relative_to).as_posix() if relative_to is not None else p.name
    return {"path":name,"bytes":p.stat().st_size,"sha256":file_sha256(p)}

def verify_file_receipts(root,receipts):
    """Verify pinned source assets; no download or rights inference."""
    root=Path(root).resolve()
    seen=set()
    for r in receipts:
        p=(root/r["path"]).resolve()
        if not p.is_relative_to(root) or p in seen:
            raise ValueError("Invalid or duplicate source asset path")
        seen.add(p)
        if not p.is_file():
            raise FileNotFoundError(p)
        if "bytes" in r and p.stat().st_size!=r["bytes"]:
            raise ValueError(f"Source size mismatch: {r['path']}")
        if file_sha256(p)!=r["sha256"]:
            raise ValueError(f"Source checksum mismatch: {r['path']}")
    return True

class SourceRegistry:
    """Small in-memory registry of exact source artifacts, not study identities."""
    def __init__(self):
        self._rows={}

    @property
    def rows(self):
        return [dict(r) for r in self._rows.values()]

    def add(self,row):
        """Register exact already-identified source fields, without locator inference."""
        from .schema import SCHEMAS
        schema=SCHEMAS["sources"]
        if set(row)-set(schema.names):
            raise ValueError("Undeclared source field")
        row={name:row.get(name) for name in schema.names}
        if any(not row.get(key) for key in ("source_id","source_type","access")):
            raise ValueError("Source ID, type and explicit access are required")
        h=row["sha256"]
        if h is not None and (not isinstance(h,str) or not re.fullmatch("[0-9a-fA-F]{64}",h)):
            raise ValueError("Invalid SHA256")
        sid=row["source_id"]
        if sid in self._rows and self._rows[sid]!=row:
            raise ValueError(f"Conflicting source registration: {sid}")
        self._rows[sid]=row
        return sid

    def register(self, source_type, locator, *, access, dataset_id=None,
                 publication_id=None, revision=None, sha256=None, licence=None,
                 title=None, retrieved_at=None, source_id=None):
        if not source_type or not str(locator) or not access:
            raise ValueError("Source type, locator and explicit access are required")
        if sha256 is not None and not re.fullmatch("[0-9a-fA-F]{64}",sha256):
            raise ValueError("Invalid SHA256")
        locator=str(locator)
        sid=source_id or stable_id("source",source_type,locator,dataset_id,
                                   publication_id,revision,sha256)
        row=dict(source_id=sid,source_type=source_type,dataset_id=dataset_id,
                 publication_id=publication_id,revision=revision,sha256=sha256,
                 licence=licence,access=access,title=title,retrieved_at=retrieved_at,
                 url=locator if locator.startswith(("https://","http://")) else None,
                 local_ref=None if locator.startswith(("https://","http://")) else locator)
        return self.add(row)
