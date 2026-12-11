"""Revision-pinned hosted catalogues and verified HaRD downloads."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

import duckdb

from .extensions import NATIVE_MANIFEST, _name
from .provenance import register_field_provenance
from .release import connect, _canonical_entries, _register_common
from .schema import CONTRACT, SCHEMA_VERSION, SCHEMA_FINGERPRINT, TABLES
from .sources import file_sha256, verify_file_receipts

_COMMON = "manifest.json"
_SHA = re.compile(r"[0-9a-fA-F]{64}")
_COMMIT = re.compile(r"[0-9a-fA-F]{40}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*")


def _relative(value):
    if not isinstance(value, str) or not value or "\\" in value or any(ord(c) < 32 for c in value):
        raise ValueError(f"Invalid archive path: {value!r}")
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or p.as_posix() != value or value == ".":
        raise ValueError(f"Invalid archive path: {value!r}")
    return value


def _receipt(entry):
    if not isinstance(entry, dict):
        raise ValueError("File receipt must be a mapping")
    path = _relative(entry.get("path"))
    digest = entry.get("sha256")
    if not isinstance(digest, str) or not _SHA.fullmatch(digest):
        raise ValueError(f"Missing or invalid SHA-256: {path}")
    out = {"path": path, "sha256": digest.lower()}
    if "bytes" in entry:
        size = entry["bytes"]
        if type(size) is not int or size < 0:
            raise ValueError(f"Invalid byte count: {path}")
        out["bytes"] = size
    if "url" in entry:
        url = entry["url"]
        if not isinstance(url, str):
            raise ValueError(f"Invalid external asset URL: {path}")
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.fragment:
            raise ValueError(f"External asset requires an HTTPS URL without credentials: {path}")
        out["url"] = url
    return out


def _merge_receipt(receipts, entry):
    r = _receipt(entry)
    p = r["path"]
    if p in {_COMMON, NATIVE_MANIFEST}:
        raise ValueError("An asset cannot overwrite a release manifest")
    if p in receipts:
        old = receipts[p]
        if any(old[k] != r[k] for k in old.keys() & r.keys()):
            raise ValueError(f"Conflicting file receipts: {p}")
        # An existing hosted catalogue file must not be replaced by an external receipt.
        if "url" in r and "url" not in old:
            raise ValueError(f"External receipt conflicts with hosted file: {p}")
        old.update(r)
    else:
        receipts[p] = r
    return p


def _table_receipt(entry):
    r = _receipt(entry)
    if not r["path"].endswith(".parquet") or "url" in r:
        raise ValueError("Relation must be hosted Parquet")
    if type(entry.get("rows")) is not int or entry["rows"] < 0:
        raise ValueError(f"Invalid relation row count: {r['path']}")
    return r


def _manifests(common_path, native_path):
    common = json.loads(common_path.read_text(encoding="utf8"))
    if (common.get("schema_version"), common.get("schema_fingerprint")) != (SCHEMA_VERSION, SCHEMA_FINGERPRINT):
        raise ValueError("Remote edition uses a different HaRD contract")
    entries = _canonical_entries(common)
    tables = common["tables"]
    release = common.get("release")
    if not isinstance(release, dict) or not release.get("release_id"):
        raise ValueError("Missing common release identity")
    if (release.get("schema_version"), release.get("schema_fingerprint")) != (SCHEMA_VERSION, SCHEMA_FINGERPRINT):
        raise ValueError("Common release schema does not match its manifest")
    receipts = {}
    for name, relative in entries.items():
        if relative is not None:
            _merge_receipt(receipts, _table_receipt(tables[name]))
    native = None
    if native_path is not None:
        native = json.loads(native_path.read_text(encoding="utf8"))
        if (native.get("schema_version"), native.get("schema_fingerprint"),
                native.get("release_id"), native.get("common_manifest_sha256")) != (
                    SCHEMA_VERSION, SCHEMA_FINGERPRINT, release["release_id"], file_sha256(common_path)):
            raise ValueError("Remote common/native manifest mismatch")
        if not isinstance(native.get("tables"), dict) or not isinstance(native.get("metadata"), dict):
            raise ValueError("Invalid native manifest")
        seen = set()
        for name, entry in native["tables"].items():
            _name(name)
            if name.casefold() in seen:
                raise ValueError("Native relation name case collision")
            seen.add(name.casefold())
            r = _table_receipt(entry)
            if r["path"] in receipts:
                raise ValueError("Duplicate native relation path")
            if not isinstance(entry.get("arrow_schema_sha256"), str) or not _SHA.fullmatch(entry["arrow_schema_sha256"]):
                raise ValueError(f"Invalid native schema receipt: {name}")
            links = entry.get("common_links")
            if not isinstance(links, list):
                raise ValueError(f"Missing native common links: {name}")
            for link in links:
                target = link.get("table")
                if target not in CONTRACT or link.get("columns") != CONTRACT[target]["pk"]:
                    raise ValueError(f"Invalid native common link: {name}")
            _merge_receipt(receipts, r)
        for field in ("source_receipts", "asset_receipts"):
            entries = native["metadata"].get(field, [])
            if not isinstance(entries, list):
                raise ValueError(f"Invalid {field}")
            for entry in entries:
                # Common native receipts always refer to files in the release.
                # External retrieval is explicitly supplied by the caller's selector.
                _merge_receipt(receipts, {k:v for k,v in entry.items() if k != "url"})
    return common, native, receipts


def _hf(token):
    try:
        from huggingface_hub import HfApi, hf_hub_download, get_token
    except ImportError as e:
        raise ImportError("Install harmonised-research-data[remote] for hosted access") from e
    if token is True:
        token = get_token()
        if not token:
            raise ValueError("No cached Hugging Face token; sign in or pass a token explicitly")
    elif token is None:
        token = False                 # Public access never sends ambient credentials.
    if token is not False and (not isinstance(token, str) or not token):
        raise ValueError("token must be a string, True (cached token), or False")
    return HfApi(token=token), hf_hub_download, token


@dataclass(frozen=True)
class _Hosted:
    repo_id: str
    revision: str
    root: str
    token: object = field(repr=False)
    members: frozenset
    fetch: object
    common_path: Path
    native_path: Path | None
    common: dict
    native: dict | None
    receipts: dict

    def member(self, path):
        return f"{self.root}/{path}" if self.root else path

    def hosted_url(self, path):
        return f"{self.base_url}/{quote(path, safe='/')}"

    @property
    def base_url(self):
        url = f"https://huggingface.co/datasets/{self.repo_id}/resolve/{self.revision}"
        return f"{url}/{quote(self.root, safe='/')}" if self.root else url

    def local_file(self, path):
        member = self.member(path)
        if member not in self.members:
            raise FileNotFoundError(f"Missing hosted member at {self.revision}: {member}")
        return Path(self.fetch(self.repo_id, member, repo_type="dataset", revision=self.revision, token=self.token))


def _open_hosted(repo_id, revision, root, token):
    if not isinstance(repo_id, str) or not _REPO.fullmatch(repo_id):
        raise ValueError("repo_id must have the form 'namespace/dataset'")
    if not isinstance(revision, str) or not revision:
        raise ValueError("Choose a revision (commit, tag or branch)")
    api, fetch, token = _hf(token)
    info = api.dataset_info(repo_id, revision=revision)
    commit = getattr(info, "sha", None)
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise ValueError("Hugging Face did not resolve an immutable commit")
    commit = commit.lower()
    if _COMMIT.fullmatch(revision) and revision.lower() != commit:
        raise ValueError("Resolved commit differs from requested immutable revision")
    siblings = getattr(info, "siblings", None)
    if siblings is None:
        members = frozenset(api.list_repo_files(repo_id, repo_type="dataset", revision=commit))
    else:
        members = frozenset(x.rfilename for x in siblings if x.rfilename)
    if root is None:
        roots = [r for r in ("", "data") if (f"{r}/" if r else "") + _COMMON in members]
        if len(roots) != 1:
            raise ValueError("Specify root: no unique manifest at repository root or data/")
        root = roots[0]
    elif root:
        root = _relative(root)
    elif root != "":
        raise ValueError("root must be a relative directory, empty string, or None")
    def member(p):
        return f"{root}/{p}" if root else p
    def file(p):
        return Path(fetch(repo_id, member(p), repo_type="dataset", revision=commit, token=token))
    if member(_COMMON) not in members:
        raise FileNotFoundError(member(_COMMON))
    common_path = file(_COMMON)
    native_path = file(NATIVE_MANIFEST) if member(NATIVE_MANIFEST) in members else None
    common, native, receipts = _manifests(common_path, native_path)
    for name, relative in _canonical_entries(common).items():
        if relative is None and member(f"tables/{name}.parquet") in members:
            raise ValueError(f"Unexpected hosted member for omitted {name}")
    for path, receipt in receipts.items():
        if "url" not in receipt and member(path) not in members:
            raise FileNotFoundError(f"Missing declared hosted member: {member(path)}")
    return _Hosted(repo_id, commit, root, token, members, fetch, common_path, native_path, common, native, receipts)


def _load_httpfs(con):
    try:
        con.execute("LOAD httpfs")
    except duckdb.Error:
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")


def connect_remote(repo_id, revision, *, root=None, token=None, database=":memory:"):
    """Query common and native relations at an immutable Hugging Face commit.

    Root defaults to the unique manifest at the repository root or data/.
    Only manifest structure/linkage and hosted membership are checked; Parquet
    data are streamed through DuckDB, not fully hashed. Use download_release()
    for complete local catalogue verification.
    """
    h = _open_hosted(repo_id, revision, root, token)
    con = duckdb.connect(str(database))
    try:
        _load_httpfs(con)
        if h.token:
            # A temporary, narrowly scoped DuckDB secret; never persisted to disk.
            con.execute("CREATE TEMPORARY SECRET hard_hf_http (TYPE http, BEARER_TOKEN ?, SCOPE ?)",
                        [h.token, h.base_url + "/"])
        _register_common(con,h.common,h.hosted_url)
        for name, entry in (h.native or {}).get("tables", {}).items():
            con.read_parquet(h.hosted_url(entry["path"])).create_view(name)
        register_field_provenance(con)
        for name, val in {
            "hard_repo_id": h.repo_id,
            "hard_remote_revision": h.revision,
            "hard_archive_root": h.base_url,
            "hard_native_metadata": json.dumps((h.native or {}).get("metadata", {})),
            "hard_hosted_members": json.dumps(sorted(h.members)),
            "hard_verification": "manifest_structure_only",
        }.items():
            con.execute(f"SET VARIABLE {name} = ?", [val])
        return con
    except Exception:
        con.close()
        raise


@dataclass(frozen=True)
class DownloadResult:
    """Verified catalogue and selected downloadable assets, not a dataset subset."""
    path: Path
    repo_id: str
    revision: str
    dataset_ids: tuple | None
    verified_files: int
    selected_assets: tuple


def _fetch_asset(h, stage, receipt):
    path = receipt["path"]
    dest = stage / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if "url" in receipt:
        # External assets never receive the Hugging Face account token.
        with urlopen(receipt["url"], timeout=120) as src, dest.open("xb") as dst:
            final_url = getattr(src, "url", receipt["url"])
            if urlsplit(final_url).scheme != "https":
                raise ValueError(f"External asset redirected away from HTTPS: {path}")
            shutil.copyfileobj(src, dst)
    else:
        shutil.copyfile(h.local_file(path), dest)
    verify_file_receipts(stage, [receipt])


def _datasets(value, con):
    if value is None:
        return None
    value = (value,) if isinstance(value, str) else tuple(value)
    if not value or any(not isinstance(x, str) or not x for x in value):
        raise ValueError("datasets must contain exact nonempty dataset IDs")
    from .citations import _selection
    resolved, _ = _selection(con, (), value, None)
    return tuple(resolved)


def download_release(repo_id, revision, destination, *, root=None, token=None,
                     datasets=None, select_assets=None, workers=8,
                     expected_archive_name=None, expected_distribution=None):
    """Atomically download and fully verify the shared and native catalogue.

    The whole canonical/native-table catalogue and required manifest receipts
    are always downloaded. Dataset IDs only scope optional separable assets.
    An archive adapter may supply select_assets(con, dataset_ids, metadata) to
    select receipt mappings (path, sha256, optional bytes and external HTTPS
    url). With no selector, no additional optional assets are downloaded.
    Expected archive name and distribution can be specified to reject an
    unintended edition before staging or installing any data.
    """
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be positive")
    destination = Path(destination).expanduser().resolve()
    if destination.exists():
        raise FileExistsError(destination)
    h = _open_hosted(repo_id, revision, root, token)
    for key, expected in (("archive_name", expected_archive_name),
                          ("distribution", expected_distribution)):
        if expected is not None:
            if not isinstance(expected, str) or not expected:
                raise ValueError(f"expected_{key} must be a nonempty string")
            actual = h.common["release"].get(key)
            if actual != expected:
                raise ValueError(f"Unexpected archive {key}: expected {expected!r}, got {actual!r}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent))
    def fetch_all(receipts):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda r: _fetch_asset(h, stage, r), receipts))
    try:
        shutil.copyfile(h.common_path, stage / _COMMON)
        if h.native_path is not None:
            shutil.copyfile(h.native_path, stage / NATIVE_MANIFEST)
        receipts = {p: dict(r) for p, r in h.receipts.items()}
        fetch_all(receipts.values())
        # Uses the existing full HaRD release/native verifier, including shared links.
        with connect(stage) as con:
            requested = _datasets(datasets, con)
            extra_paths = set()
            if select_assets is not None:
                metadata = (h.native or {}).get("metadata", {})
                for entry in select_assets(con, requested, metadata):
                    extra_paths.add(_merge_receipt(receipts, entry))
        additional = extra_paths - set(h.receipts)
        omitted={f"tables/{name}.parquet" for name,rel in _canonical_entries(h.common).items() if rel is None}
        if additional & omitted:
            raise ValueError("Optional asset conflicts with omitted canonical table")
        fetch_all(receipts[p] for p in sorted(additional))
        # Receipts can add a size check to an existing verified file.
        verify_file_receipts(stage, [receipts[p] for p in extra_paths])
        if destination.exists():
            raise FileExistsError(destination)
        stage.rename(destination)
        return DownloadResult(destination, repo_id, h.revision, requested, len(receipts), tuple(sorted(extra_paths)))
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def add_remote_cli(sub):
    """Register remote commands in the common CLI."""
    q = sub.add_parser("remote-sql", help="Query a pinned hosted catalogue")
    q.add_argument("repo_id"); q.add_argument("revision"); q.add_argument("sql")
    d = sub.add_parser("download", help="Download and verify a hosted catalogue")
    d.add_argument("repo_id"); d.add_argument("revision"); d.add_argument("destination")
    d.add_argument("--dataset", action="append", dest="datasets", help="Exact dataset ID (catalogue remains complete)")
    d.add_argument("--expected-archive-name", help="Reject a different archive name")
    d.add_argument("--expected-distribution", help="Reject a different archive distribution")
    for p in (q, d):
        p.add_argument("--root", help="Archive directory (default auto-detect root/data)")
        p.add_argument("--token", action="store_true", help="Use the cached Hugging Face account token")


def run_remote_cli(a):
    if a.command == "remote-sql":
        with connect_remote(a.repo_id, a.revision, root=a.root, token=a.token) as con:
            con.execute(a.sql).show()
    else:
        res = download_release(a.repo_id, a.revision, a.destination, root=a.root, token=a.token, datasets=a.datasets,
                               expected_archive_name=a.expected_archive_name, expected_distribution=a.expected_distribution)
        print(f"Verified {res.verified_files} files; full catalogue at {res.path} ({res.repo_id}@{res.revision})")
