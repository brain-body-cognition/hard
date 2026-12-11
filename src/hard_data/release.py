"""Immutable Parquet release bundles and DuckDB access."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import tempfile
import duckdb
import pyarrow.parquet as pq
from .schema import (TABLES, SCHEMAS, SCHEMA_VERSION, SCHEMA_FINGERPRINT,
                     complete_tables, table, empty_table)
from .validation import validate, ValidationError

from .sources import file_sha256 as sha256

def release_tables(tables, *, release_id, archive_name, version, distribution,
                   manifest_source_id, coverage, revision=None):
    """Attach metadata; coverage is explicitly provided for every data relation."""
    tables=complete_tables(tables)
    required=set(TABLES)-{"releases","release_coverage"}
    if set(coverage)!=required:
        raise ValueError("Coverage must explicitly name every data relation")
    if len(tables["releases"]) or len(tables["release_coverage"]):
        raise ValueError("Release metadata already present")
    tables["releases"]=table("releases",[dict(
        release_id=release_id, archive_name=archive_name, version=version,
        distribution=distribution, revision=revision, schema_version=SCHEMA_VERSION,
        schema_fingerprint=SCHEMA_FINGERPRINT, installed_schema_fingerprint=SCHEMA_FINGERPRINT,
        manifest_source_id=manifest_source_id)])
    entries={**coverage,"releases":"present","release_coverage":"present"}
    tables["release_coverage"]=table("release_coverage",[
        dict(coverage_id=f"{release_id}:{name}",release_id=release_id,
             table_name=name,availability=entries[name]) for name in TABLES])
    return validate(tables)

def _metadata(tables):
    releases=tables["releases"].to_pylist()
    if len(releases)!=1:
        raise ValidationError(["releases: exactly one release per bundle"])
    release=releases[0]
    if release["schema_version"]!=SCHEMA_VERSION or release["schema_fingerprint"]!=SCHEMA_FINGERPRINT or release["installed_schema_fingerprint"]!=SCHEMA_FINGERPRINT:
        raise ValidationError(["releases: schema version/fingerprint mismatch"])
    coverage=tables["release_coverage"].to_pylist()
    overall=[r for r in coverage if r["dataset_id"] is None and r["scope"] is None]
    byname={r["table_name"]:r["availability"] for r in overall}
    if len(overall)!=len(TABLES) or set(byname)!=set(TABLES):
        raise ValidationError(["release_coverage: exactly one overall state per common relation"])
    for name,state in byname.items():
        n=len(tables[name])
        if state!="present" and n:
            raise ValidationError([f"release_coverage: {name} has rows but is {state}"])
    return release, coverage

def write_release(path,tables):
    """Write a complete logical release, storing only nonempty canonical relations."""
    path=Path(path)
    if path.exists(): raise FileExistsError(path)
    tables=validate(tables)
    release,coverage=_metadata(tables)
    path.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix=f".{path.name}-",dir=path.parent))
    try:
        (staging/"tables").mkdir()
        manifest={"schema_version":SCHEMA_VERSION,"schema_fingerprint":SCHEMA_FINGERPRINT,
                  "release":release,"coverage":coverage,"tables":{}}
        for name in TABLES:
            if not len(tables[name]):
                manifest["tables"][name]={"path":None,"rows":0,"sha256":None}
                continue
            rel=f"tables/{name}.parquet"
            p=staging/rel
            pq.write_table(tables[name],p,compression="zstd")
            manifest["tables"][name]={"path":rel,"rows":len(tables[name]),"sha256":sha256(p)}
        (staging/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True,default=str)+"\n")
        # Check the exact written files before publishing the local directory.
        read_release(staging)
        if path.exists(): raise FileExistsError(path)
        staging.rename(path)
    finally:
        if staging.exists(): shutil.rmtree(staging)
    return path

def _canonical_path(name, entry):
    """Return the exact physical path or None for an explicitly omitted empty table."""
    if not isinstance(entry,dict) or type(entry.get("rows")) is not int or entry["rows"]<0:
        raise ValidationError([f"manifest: invalid row count for {name}"])
    if entry.get("path") is None:
        if entry != {"path":None,"rows":0,"sha256":None}:
            raise ValidationError([f"manifest: invalid omitted table entry for {name}"])
        return None
    expected=f"tables/{name}.parquet"
    if entry["path"]!=expected:
        raise ValidationError([f"manifest: incorrect path for {name}"])
    digest=entry.get("sha256")
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
        raise ValidationError([f"manifest: invalid hash for {name}"])
    return expected

def _canonical_entries(manifest):
    entries=manifest.get("tables")
    if not isinstance(entries,dict) or set(entries)!=set(TABLES):
        raise ValidationError(["manifest: incomplete canonical table set"])
    return {name:_canonical_path(name,entries[name]) for name in TABLES}

def _register_common(con,manifest,resolve,*,prefix=""):
    """Keep all logical relations queryable, including typed omitted empties."""
    for name,path in _canonical_entries(manifest).items():
        if path is None:
            con.register(prefix+name,empty_table(name))
        else:
            con.read_parquet(str(resolve(path))).create_view(prefix+name)

def read_release(path, *, verify=True):
    """Read typed Parquet relations and verify manifest, bytes and constraints."""
    path=Path(path)
    manifest=json.loads((path/"manifest.json").read_text())
    if manifest["schema_version"]!=SCHEMA_VERSION or manifest["schema_fingerprint"]!=SCHEMA_FINGERPRINT:
        raise ValidationError(["manifest: unsupported schema"])
    tables={}
    for name,relative in _canonical_entries(manifest).items():
        entry=manifest["tables"][name]
        if relative is None:
            if (path/"tables"/f"{name}.parquet").exists():
                raise ValidationError([f"manifest: unexpected physical file for omitted {name}"])
            tables[name]=empty_table(name)
            continue
        p=path/relative
        if not p.is_file():
            raise ValidationError([f"manifest: missing declared physical file for {name}"])
        if verify and sha256(p)!=entry["sha256"]:
            raise ValidationError([f"manifest: hash mismatch for {name}"])
        data=pq.read_table(p)
        if not data.schema.equals(SCHEMAS[name],check_metadata=False) or len(data)!=entry["rows"]:
            raise ValidationError([f"manifest: schema/count mismatch for {name}"])
        tables[name]=data
    if verify:
        tables=validate(tables)
        release,coverage=_metadata(tables)
        if manifest["release"]!=release or manifest["coverage"]!=coverage:
            raise ValidationError(["manifest: release/coverage mismatch"])
    return tables

def connect(path, *, verify=True, include_native=True):
    """Return a DuckDB connection with identically named common relations."""
    tables=read_release(path,verify=verify)
    if verify:
        from .extensions import NATIVE_MANIFEST
        if not (Path(path)/NATIVE_MANIFEST).is_file():
            from .provenance import require_native_scope_manifest
            require_native_scope_manifest(tables)
    con=duckdb.connect()
    try:
        manifest=json.loads((Path(path)/"manifest.json").read_text())
        _register_common(con,manifest,lambda rel:Path(path)/rel)
        if include_native:
            from .extensions import register_native
            register_native(con,path,verify=verify)
        from .provenance import register_field_provenance
        register_field_provenance(con)
        return con
    except Exception:
        con.close()
        raise
