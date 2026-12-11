"""Local source-to-archive orchestration shared by specialist adapters."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

from .extensions import NATIVE_MANIFEST, read_native_manifest
from .provenance import require_native_scope_manifest
from .release import read_release
from .sources import file_sha256


def source_inventory(root):
    """Return deterministic relative source names and SHA-256 receipts.

    This does not copy files, establish access rights or infer source identity.
    Compare inventories before and after staging when the input is mutable.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(root)
    return {p.relative_to(root).as_posix(): file_sha256(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


def publish_archive(output, build, *, source_dirs=()):
    """Build, validate and publish a new local archive.

    `build(work, target)` receives a temporary working directory and an unused
    path at which it must create the complete common and specialist bundle.
    Source extraction, scientific interpretation and source receipts remain
    the adapter's responsibility. The final output is never an input directory.
    """
    output = Path(output).resolve()
    sources = tuple(Path(p).resolve() for p in source_dirs)
    if output.exists():
        raise FileExistsError(output)
    for source in sources:
        if not source.is_dir():
            raise FileNotFoundError(source)
        if output == source or output.is_relative_to(source) or source.is_relative_to(output):
            raise ValueError("Choose a fresh output directory separate from original inputs")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as tmp:
        work = Path(tmp)
        target = work / "archive"
        build(work, target)
        if not target.is_dir() or target.is_symlink():
            raise ValueError("Adapter did not create its requested archive directory")
        tables = read_release(target)
        if (target / NATIVE_MANIFEST).is_file():
            read_native_manifest(target)
        else:
            require_native_scope_manifest(tables)
        if output.exists():
            raise FileExistsError(output)
        target.rename(output)
    return output


def ingest_source(source_dir, output, build):
    """Single-source convenience form; `build(source_dir, work, target)`."""
    source = Path(source_dir).resolve()
    return publish_archive(output, lambda work, target: build(source, work, target),
                           source_dirs=(source,))


def ingest_cli(ingest, *, description=None, plan=None, argv=None):
    """Run a specialist's single-dataset local ingestion command.

    `ingest(dataset, source_dir, output)` resolves the named specialist adapter.
    An optional no-argument `plan` callback lists supported datasets and source
    layouts. Multi-source commands may use publish_archive directly.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--dataset", help="Specialist dataset or adapter name")
    parser.add_argument("--source-dir", type=Path, help="Authorised original source directory")
    parser.add_argument("--output", type=Path, help="Fresh output archive directory")
    if plan is not None:
        parser.add_argument("--plan", action="store_true", help="List available datasets")
    args = parser.parse_args(argv)
    if plan is not None and args.plan:
        if args.dataset or args.source_dir or args.output:
            parser.error("--plan cannot be combined with ingestion arguments")
        result = plan()
    else:
        if not all((args.dataset, args.source_dir, args.output)):
            parser.error("--dataset, --source-dir and --output are required")
        result = ingest(args.dataset, args.source_dir, args.output)
    if result is not None:
        print(result)
    return result
