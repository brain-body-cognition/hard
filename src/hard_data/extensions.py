"""Native specialist relation manifests and shared-link checks."""
from pathlib import Path
import hashlib
import json
import re
import duckdb
import pyarrow.parquet as pq
from .schema import SCHEMAS, TABLES, CONTRACT, SCHEMA_VERSION, SCHEMA_FINGERPRINT
from .validation import ValidationError
from .provenance import validate_scopes, SOURCE_ORIGINS, ACTIVITY_TYPES

NATIVE_MANIFEST = "native-manifest.json"

from .sources import file_sha256 as _hash, verify_file_receipts

def _path(root,value):
    root=Path(root).resolve()
    p=(root/Path(value)).resolve()
    if not p.is_relative_to(root) or p.suffix!=".parquet":
        raise ValueError(f"Native relation must be a Parquet path inside release: {value}")
    return p

def _name(name):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",name):
        raise ValueError(f"Invalid native relation name: {name!r}")
    if name.casefold() in {n.casefold() for n in TABLES} | {"field_provenance"}:
        raise ValueError(f"Native relation collides with canonical table: {name}")
    return name

def _links(schema):
    # Shared entities have one canonical primary key and type. Recognise
    # those same field names in native relations. Native source identifiers
    # that have a different meaning must be named distinctly by the adapter.
    result=[]
    names=set(schema.names)
    if 'participant_id' in names and 'dataset_id' not in names:
        raise ValidationError(['Native participant_id requires canonical dataset_id scope'])
    if 'session_id' in names and not {'dataset_id','participant_id'}<=names:
        raise ValidationError(['Native session_id requires canonical dataset/participant scope'])
    for target,spec in CONTRACT.items():
        pk=spec["pk"]
        # Only stable entity primary keys are foreign-key candidates, not
        # composite edge keys (such as person_links, source_links).
        if len(pk)>1 and target not in ("participants","sessions"):
            continue
        if set(pk)<=names:
            for k in pk:
                if schema.field(k).type != SCHEMAS[target].field(k).type:
                    raise ValidationError([f"Native column {k}: type differs from {target}.{k}"])
            result.append({"table":target,"columns":pk})
    return result

def _entry(root,name,path):
    _name(name)
    p=_path(root,path)
    pf=pq.ParquetFile(p)
    schema=pf.schema_arrow
    return {
        "path":p.relative_to(Path(root).resolve()).as_posix(),
        "rows":pf.metadata.num_rows,
        "sha256":_hash(p),
        "arrow_schema_sha256":hashlib.sha256(schema.serialize().to_pybytes()).hexdigest(),
        "common_links":_links(schema),
    }

def _common_manifest(root):
    p=Path(root)/"manifest.json"
    m=json.loads(p.read_text())
    if m.get("schema_version")!=SCHEMA_VERSION or m.get("schema_fingerprint")!=SCHEMA_FINGERPRINT:
        raise ValidationError(["Native extension requires the same HaRD schema"])
    return m,_hash(p)

def write_native_manifest(root,tables,*,metadata=None):
    """Register specialist Parquet relations in an existing common bundle.

    The files must already be present. No native measurement is copied or
    converted. Shared FK names/types are checked against the HaRD contract.
    This writer refuses a second native manifest; new versions use a new bundle.
    """
    root=Path(root)
    path=root/NATIVE_MANIFEST
    if path.exists(): raise FileExistsError(path)
    m,digest=_common_manifest(root)
    names=[_name(name) for name in tables]
    if len(set(n.casefold() for n in names))!=len(names):
        raise ValueError("Native relation name case collision")
    entries={name:_entry(root,name,p) for name,p in tables.items()}
    if len({x["path"] for x in entries.values()})!=len(entries):
        raise ValueError("Same native table file registered twice")
    native={"schema_version":SCHEMA_VERSION,"schema_fingerprint":SCHEMA_FINGERPRINT,
            "release_id":m["release"]["release_id"],"common_manifest_sha256":digest,
            "tables":entries,"metadata":metadata or {}}
    _validate_links(root,native)
    _validate_source_receipts(root,native)
    with path.open("x",encoding="utf8") as out:
        json.dump(native,out,indent=2,sort_keys=True)
        out.write("\n")
    return native

def _validate_links(root,manifest):
    con=duckdb.connect(config={"memory_limit":"2GB","threads":2})
    try:
        from .release import _register_common
        common,_=_common_manifest(root)
        _register_common(con,common,lambda rel:Path(root)/rel,prefix="hard_data_")
        schemas = {}
        for name,entry in manifest["tables"].items():
            schemas[name]=pq.ParquetFile(_path(root,entry["path"])).schema_arrow
            con.read_parquet(str(_path(root,entry["path"]))).create_view("native_"+name)
            for link in entry["common_links"]:
                target=link["table"];cols=link["columns"]
                if target not in CONTRACT or cols!=CONTRACT[target]["pk"]:
                    raise ValidationError([f"{name}: invalid native common-link declaration"])
                quoted=[f'"{c}"' for c in cols]
                present=" AND ".join(f"a.{c} IS NOT NULL" for c in quoted)
                join=" AND ".join(f"a.{c}=b.{c}" for c in quoted)
                if con.execute(f"SELECT 1 FROM native_{name} a WHERE {present} AND NOT EXISTS "
                               f"(SELECT 1 FROM hard_data_{target} b WHERE {join}) LIMIT 1").fetchall():
                    raise ValidationError([f"{name}: unresolved native common FK {cols} -> {target}"])
        failures=[]
        relations={n:"hard_data_"+n for n in TABLES}
        relations.update({n:"native_"+n for n in manifest["tables"]})
        validate_scopes(con,relations,schemas,lambda n,e: failures.append(f"{n}: {e}"))
        if failures: raise ValidationError(failures)
        # A new scoped native declaration must name a registered native table.
        for table in ("assertions","derived_fields","derivation_inputs"):
            refs=con.execute(f"""SELECT DISTINCT entity_table FROM hard_data_{table}
                WHERE CASE WHEN json_valid(entity_key) THEN json_extract(entity_key,'$."$scope"') IS NOT NULL ELSE FALSE END""").fetchall()
            if table=="assertions":
                refs+=con.execute("SELECT DISTINCT entity_table FROM hard_data_assertions WHERE method IN ("+
                                  ",".join("?" for _ in SOURCE_ORIGINS)+")",list(SOURCE_ORIGINS)).fetchall()
            elif table=="derived_fields":
                refs+=con.execute("SELECT DISTINCT entity_table FROM hard_data_derived_fields JOIN hard_data_derivations USING(derivation_id) WHERE activity_type IN ("+
                                  ",".join("?" for _ in ACTIVITY_TYPES)+")",list(ACTIVITY_TYPES)).fetchall()
            missing={r[0] for r in refs}-set(relations)
            if missing: raise ValidationError([f"{table}: unknown scoped native relation {sorted(map(str,missing))}"])
    finally:
        con.close()

def _validate_source_receipts(root,manifest):
    meta=manifest.get("metadata",{})
    for field,label in (("source_receipts","source"),("asset_receipts","asset")):
        try:
            verify_file_receipts(root,meta.get(field,[]))
        except (ValueError,OSError,TypeError,KeyError) as exc:
            raise ValidationError([f"Declared local {label} receipts: {exc}"]) from exc

def read_native_manifest(root,*,verify=True):
    """Read and validate specialist table hashes, schemas and common links."""
    root=Path(root);path=root/NATIVE_MANIFEST
    manifest=json.loads(path.read_text())
    m,digest=_common_manifest(root)
    if (manifest["schema_version"]!=SCHEMA_VERSION or
        manifest["schema_fingerprint"]!=SCHEMA_FINGERPRINT or
        manifest["release_id"]!=m["release"]["release_id"] or
        manifest["common_manifest_sha256"]!=digest):
        raise ValidationError(["Native manifest does not describe this common release"])
    names=[_name(name) for name in manifest["tables"]]
    if len(set(n.casefold() for n in names))!=len(names):
        raise ValidationError(["Native relation name case collision"])
    if len({x["path"] for x in manifest["tables"].values()})!=len(names):
        raise ValidationError(["Duplicate native table path"])
    for name,entry in manifest["tables"].items():
        _path(root,entry["path"])
        if verify:
            p=_path(root,entry["path"])
            if _hash(p)!=entry["sha256"]:
                raise ValidationError([f"{name}: native file hash mismatch"])
            try:
                actual=_entry(root,name,entry["path"])
            except Exception as exc:
                raise ValidationError([f"{name}: cannot read native Parquet schema: {exc}"]) from exc
            if actual!=entry:
                raise ValidationError([f"{name}: native schema or row count mismatch"])
    if verify:
        _validate_links(root,manifest)
        _validate_source_receipts(root,manifest)
    return manifest

def register_native(con,root,*,verify=True):
    """Register domain relations in an existing DuckDB HaRD connection."""
    path=Path(root)/NATIVE_MANIFEST
    if not path.exists(): return None
    manifest=read_native_manifest(root,verify=verify)
    for name,entry in manifest["tables"].items():
        con.read_parquet(str(_path(root,entry["path"]))).create_view(name)
    return manifest
