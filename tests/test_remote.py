import hashlib
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import hard_data
from hard_data import remote

COMMIT = "a" * 40
REPO = "example/materials"


def _bundle(path, native=True):
    # Domain-neutral materials archive: two unrelated sources, global catalogue,
    # one common specialist relation, one separable optional data file each.
    ids = ["osf:a", "zenodo:b"]
    pubs = [{"id": p, "type": "dataset", "title": f"Materials {p}", "issued": {"date-parts": [[2026]]}}
            for p in ids]
    t = {
        "datasets": hard_data.table("datasets", [dict(dataset_id=d, name=d) for d in ids]),
        "sources": hard_data.table("sources",
            [dict(source_id=d+":source", source_type="dataset", dataset_id=d, access="public", url="https://example.org/"+d) for d in ids]
            + [dict(source_id=d+":citation", source_type="publication", publication_id=d, access="public") for d in ids]
            + [dict(source_id="manifest", source_type="manifest", access="public")]),
        "dataset_versions": hard_data.table("dataset_versions", [dict(dataset_version_id=d+":v", dataset_id=d, source_id=d+":source", version="1") for d in ids]),
        "dataset_aliases": hard_data.table("dataset_aliases",
            [dict(dataset_id=d, archive_name="materials", source_namespace="shared", source_id=d+":source") for d in ids]
            + [dict(dataset_id=ids[0], archive_name="materials", source_namespace="osf_alias", source_id=ids[0]+":source")]),
        "publications": hard_data.table("publications", [dict(publication_id=p["id"], title=p["title"], publication_year=2026, citation=json.dumps(p)) for p in pubs]),
        "source_links": hard_data.table("source_links", [dict(from_source_id=d+":source", to_source_id=d+":citation", relation="References") for d in ids]),
    }
    coverage = {n: "present" if n in t and len(t[n]) else "not_collected"
                for n in hard_data.TABLES if n not in ("releases", "release_coverage")}
    hard_data.write_release(path, hard_data.release_tables(t, release_id="materials-1", archive_name="materials",
        version="1", distribution="public", manifest_source_id="manifest", coverage=coverage))
    if native:
        (path/"native").mkdir()
        pq.write_table(pa.table({"dataset_id": ids, "elasticity": [1.5, 2.1]}), path/"native/elasticity.parquet")
        (path/"sources").mkdir(); (path/"sources/notes.txt").write_text("source notes")
        required = hard_data.file_receipt(path/"sources/notes.txt", relative_to=path)
        (path/"blocks").mkdir(); (path/"blocks/a.txt").write_text("block a"); (path/"blocks/b.txt").write_text("block b")
        optional = {d: hard_data.file_receipt(path/"blocks"/(s+".txt"), relative_to=path) for d, s in zip(ids, ("a", "b"))}
        hard_data.write_native_manifest(path, {"elasticity": "native/elasticity.parquet"},
            metadata={"source_receipts": [required], "blocks": optional})
    return path


def _mock_hub(monkeypatch, host, *, resolved=COMMIT):
    calls = []
    files = sorted(p.relative_to(host).as_posix() for p in host.rglob("*") if p.is_file())
    class API:
        def dataset_info(self, repo_id, revision):
            calls.append(("resolve", repo_id, revision))
            return SimpleNamespace(sha=resolved, siblings=[SimpleNamespace(rfilename=p) for p in files])
    def fetch(repo_id, member, *, repo_type, revision, token):
        assert repo_type == "dataset"
        calls.append(("fetch", member, revision, token))
        return host/member
    def hf(token):
        return API(), fetch, False if token is None else token
    monkeypatch.setattr(remote, "_hf", hf)
    return calls


def _local_stream(monkeypatch, host):
    # Fake Hugging Face metadata and reads, not a fake SQL engine or verifier.
    monkeypatch.setattr(remote, "_load_httpfs", lambda con: None)
    monkeypatch.setattr(remote._Hosted, "hosted_url", lambda h,p: str(host/h.member(p)))


def _select(con, datasets, metadata):
    ids = datasets or tuple(r[0] for r in con.execute("SELECT dataset_id FROM datasets ORDER BY 1").fetchall())
    return [metadata["blocks"][i] for i in ids]


@pytest.mark.parametrize("layout", ["data", ""])
def test_remote_sql_and_citations(monkeypatch, tmp_path, layout):
    host = tmp_path/"host"; host.mkdir()
    path = host/layout if layout else tmp_path/"root"
    _bundle(path)
    if not layout:
        host = path
    calls = _mock_hub(monkeypatch, host); _local_stream(monkeypatch, host)
    with hard_data.connect_remote(REPO, "v1") as con:
        assert con.execute("SELECT dataset_id, elasticity FROM elasticity JOIN datasets USING(dataset_id) ORDER BY 1").fetchall() == [("osf:a",1.5),("zenodo:b",2.1)]
        assert con.execute("SELECT getvariable('hard_remote_revision'),getvariable('hard_verification')").fetchone() == (COMMIT,"manifest_structure_only")
        assert hard_data.citations(con, "osf_alias")[0]["id"] == "osf:a"
        assert con.execute("SELECT count(*) FROM participants").fetchone()==(0,)
        assert con.execute("SELECT count(*) FROM datasets LEFT JOIN participants USING(dataset_id)").fetchone()==(2,)
    assert calls[0] == ("resolve", REPO, "v1")
    assert {r[1] for r in calls[1:]} == {(layout+"/" if layout else "")+"manifest.json", (layout+"/" if layout else "")+"native-manifest.json"}
    assert all(r[2] == COMMIT and r[3] is False for r in calls[1:])


def test_selective_download_is_full_catalogue(monkeypatch, tmp_path):
    host = tmp_path/"host"; _bundle(host/"data")
    calls = _mock_hub(monkeypatch, host)
    dest = tmp_path/"subset"
    report = hard_data.download_release(REPO, "v1", dest, datasets=["osf_alias"], select_assets=_select)
    assert report.path == dest and report.revision == COMMIT and report.dataset_ids == ("osf:a",)
    assert report.selected_assets == ("blocks/a.txt",)
    assert report.verified_files == len(list((host/"data"/"tables").glob("*.parquet"))) + 3
    assert (dest/"blocks/a.txt").read_text() == "block a"
    assert not (dest/"blocks/b.txt").exists()
    assert (dest/"sources/notes.txt").is_file()
    with hard_data.connect(dest) as con:
        assert con.execute("SELECT count(*) FROM datasets").fetchone() == (2,)
        assert con.execute("SELECT count(*) FROM elasticity").fetchone() == (2,)
    assert "data/blocks/b.txt" not in [r[1] for r in calls if r[0]=="fetch"]
    # No new download into an existing immutable local bundle.
    with pytest.raises(FileExistsError): hard_data.download_release(REPO, COMMIT, dest)
    with pytest.raises(ValueError, match="Ambiguous dataset alias"):
        hard_data.download_release(REPO, COMMIT, tmp_path/"ambiguous", datasets=["shared"], select_assets=_select)
    assert not (tmp_path/"ambiguous").exists()


def test_summary_only_and_no_selector(monkeypatch,tmp_path):
    host=_bundle(tmp_path/"host", native=False)
    _mock_hub(monkeypatch,host); _local_stream(monkeypatch,host)
    with hard_data.connect_remote(REPO,COMMIT) as con:
        assert con.execute("SELECT count(*) FROM datasets").fetchone()==(2,)
    res=hard_data.download_release(REPO,COMMIT,tmp_path/"summary",datasets=["zenodo:b"])
    assert res.verified_files == len(list((host/"tables").glob("*.parquet"))) and res.selected_assets == ()
    assert len(hard_data.read_release(res.path)["datasets"]) == 2
    assert not (res.path/"tables/participants.parquet").exists()
    assert hard_data.read_release(res.path)["participants"].schema==hard_data.SCHEMAS["participants"]


def test_manifest_link_and_immutable_revision(monkeypatch,tmp_path):
    host=tmp_path/"host"; p=_bundle(host/"data")
    _mock_hub(monkeypatch, host)
    with pytest.raises(ValueError,match="Resolved commit differs"):
        hard_data.download_release(REPO, "b"*40,tmp_path/"badpin")
    native=p/"native-manifest.json"; m=json.loads(native.read_text())
    m["common_manifest_sha256"]="0"*64
    native.write_text(json.dumps(m))
    with pytest.raises(ValueError,match="common/native manifest mismatch"):
        hard_data.connect_remote(REPO,COMMIT)


def test_malformed_manifest_path_and_corruption(monkeypatch,tmp_path):
    host=tmp_path/"host"; p=_bundle(host/"data")
    _mock_hub(monkeypatch,host)
    native=p/"native-manifest.json"; m=json.loads(native.read_text()); old=native.read_bytes()
    m["tables"]["elasticity"]["path"]="../elasticity.parquet"
    native.write_text(json.dumps(m))
    with pytest.raises(ValueError,match="Invalid archive path"):
        hard_data.download_release(REPO,COMMIT,tmp_path/"unsafe")
    native.write_bytes(old)
    (p/"native/elasticity.parquet").write_bytes(b"wrong")
    with pytest.raises(ValueError,match="checksum mismatch"):
        hard_data.download_release(REPO,COMMIT,tmp_path/"badbytes")
    assert not (tmp_path/"badbytes").exists()


def test_external_optional_receipt(monkeypatch,tmp_path):
    host=tmp_path/"host"; _bundle(host/"data")
    _mock_hub(monkeypatch,host)
    content=b"external observation"
    url="https://example.org/pinned/observation"
    class Response(BytesIO):
        pass
    def open_external(value, timeout):
        assert value==url
        r=Response(content); r.url=url; return r
    monkeypatch.setattr(remote,"urlopen",open_external)
    def select(con,datasets,metadata):
        return [{"path":"external/obs.bin","sha256":hashlib.sha256(content).hexdigest(),"bytes":len(content),"url":url}]
    report=hard_data.download_release(REPO,COMMIT,tmp_path/"out",select_assets=select)
    assert (report.path/"external/obs.bin").read_bytes()==content

def test_expected_release_identity_before_staging(monkeypatch, tmp_path):
    host=tmp_path/"host"; _bundle(host/"data")
    calls=_mock_hub(monkeypatch,host)
    for arguments, field in [
            ({"expected_archive_name":"wrong"},"archive_name"),
            ({"expected_distribution":"private"},"distribution")]:
        dest=tmp_path/field/"archive"
        calls.clear()
        with pytest.raises(ValueError,match=f"Unexpected archive {field}"):
            hard_data.download_release(REPO, COMMIT, dest, **arguments)
        assert not dest.parent.exists()
        assert {r[1] for r in calls if r[0]=="fetch"}=={"data/manifest.json","data/native-manifest.json"}
    report=hard_data.download_release(REPO, COMMIT, tmp_path/"verified",
            expected_archive_name="materials",expected_distribution="public")
    with hard_data.connect(report.path) as con:
        assert con.execute("SELECT archive_name, distribution FROM releases").fetchone()==("materials","public")


def test_remote_declared_missing_nonempty_and_bad_omission(monkeypatch,tmp_path):
    host=_bundle(tmp_path/"host",native=False)
    m=json.loads((host/"manifest.json").read_text())
    (host/"tables/datasets.parquet").unlink()
    _mock_hub(monkeypatch,host)
    with pytest.raises(FileNotFoundError,match="Missing declared hosted member"):
        hard_data.download_release(REPO,COMMIT,tmp_path/"missing")
    m["tables"]["datasets"]={"path":None,"rows":2,"sha256":None}
    (host/"manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError,match="invalid omitted table"):
        hard_data.download_release(REPO,COMMIT,tmp_path/"bad")
