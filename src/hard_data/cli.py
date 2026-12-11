"""Inspect and validate HaRD release bundles."""
import argparse
import json
import duckdb
from .schema import CONTRACT, SCHEMA_VERSION, SCHEMA_FINGERPRINT
from .release import read_release
from .provenance import PROVENANCE_CONTRACT, require_native_scope_manifest
from .extensions import read_native_manifest, NATIVE_MANIFEST
from pathlib import Path
from .remote import add_remote_cli, run_remote_cli
from .export import export_csv

def main():
    p=argparse.ArgumentParser(prog="hard-data")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("schema",help="Print the authoritative contract")
    v=sub.add_parser("validate",help="Verify a local bundle");v.add_argument("path")
    e=sub.add_parser("export",help="Export a Parquet file or local HaRD relation to CSV")
    e.add_argument("source");e.add_argument("--output",required=True)
    selectors=e.add_mutually_exclusive_group()
    selectors.add_argument("--table");selectors.add_argument("--sql")
    add_remote_cli(sub)
    a=p.parse_args()
    if a.command=="export":
        try:
            export_csv(a.source,a.output,table=a.table,sql=a.sql)
        except (ValueError,OSError,duckdb.Error) as exc:
            p.error(str(exc))
        print(f"Exported {a.output}"); return
    if a.command in ("remote-sql", "download"):
        run_remote_cli(a); return
    if a.command=="schema":
        print(json.dumps({"version":SCHEMA_VERSION,"fingerprint":SCHEMA_FINGERPRINT,"tables":CONTRACT,"provenance":PROVENANCE_CONTRACT},indent=2))
    else:
        tables=read_release(a.path)
        root=Path(a.path)
        if (root/NATIVE_MANIFEST).is_file():
            native=read_native_manifest(root)
            meta=native.get("metadata",{})
            count=len(meta.get("source_receipts",[]))
            assets=len(meta.get("asset_receipts",[]))
            print(f"Valid HaRD {SCHEMA_VERSION} release: {len(tables)} common relations, "
                  f"{len(native['tables'])} native relations, {count} declared local source receipts, "
                  f"{assets} declared local asset receipts")
        else:
            require_native_scope_manifest(tables)
            print(f"Valid HaRD {SCHEMA_VERSION} release: {len(tables)} common relations (no native manifest)")
