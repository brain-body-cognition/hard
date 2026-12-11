from pathlib import Path
import importlib.util

import pytest

from hard_data.ingestion import ingest_cli, ingest_source, publish_archive, source_inventory


def test_source_inventory_and_immutable_output(tmp_path):
    raw = tmp_path / "originals"
    raw.mkdir()
    source = raw / "data.txt"
    source.write_text("original")
    before = source_inventory(raw)
    assert list(before) == ["data.txt"]
    source.write_text("changed")
    assert source_inventory(raw) != before
    with pytest.raises(FileExistsError):
        ingest_source(raw, raw, lambda *_: None)
    with pytest.raises(ValueError, match="separate"):
        ingest_source(raw, raw / "child", lambda *_: None)
    with pytest.raises(FileNotFoundError):
        ingest_source(tmp_path / "missing", tmp_path / "archive", lambda *_: None)


def test_invalid_source_archive_not_published(tmp_path):
    raw = tmp_path / "originals"
    raw.mkdir()
    out = tmp_path / "output"
    def fail(source, work, target):
        assert source == raw and work == target.parent
        target.mkdir()
        (target / "partial").write_text("not an archive")
        raise RuntimeError("source interpretation failed")
    with pytest.raises(RuntimeError, match="interpretation"):
        ingest_source(raw, out, fail)
    assert not out.exists()
    assert set(tmp_path.iterdir()) == {raw}

    def incomplete(work, target):
        target.mkdir()
        (target / "partial").write_text("not an archive")
    with pytest.raises(FileNotFoundError):
        publish_archive(out, incomplete, source_dirs=[raw])
    assert not out.exists()
    assert set(tmp_path.iterdir()) == {raw}


def test_cli_arguments_and_plan(tmp_path, capsys):
    called = []
    def ingest(name, source, out):
        called.append((name, source, out))
        return out
    parsed = ingest_cli(ingest, argv=["--dataset","choice","--source-dir",str(tmp_path),
                                      "--output",str(tmp_path/"new")])
    assert parsed == tmp_path / "new"
    assert called == [("choice", tmp_path, tmp_path/"new")]
    assert ingest_cli(ingest, plan=lambda: "choice", argv=["--plan"]) == "choice"
    assert capsys.readouterr().out.endswith("choice\n")
    with pytest.raises(SystemExit):
        ingest_cli(ingest, argv=["--dataset","choice"])
    with pytest.raises(SystemExit):
        ingest_cli(ingest, plan=lambda: "choice", argv=["--plan","--dataset","choice"])
