import csv
import importlib.util
import sys
from pathlib import Path

import pytest
from hard_data.cli import main


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    p=Path(__file__).parents[1]/"examples"/"behavioural_archive.py"
    spec=importlib.util.spec_from_file_location("behavioural_archive",p)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod.build(tmp_path_factory.mktemp("csv-source")/"choice")


def _run(monkeypatch,*args):
    monkeypatch.setattr(sys,"argv",["hard-data","export",*map(str,args)])
    main()


def _rows(path):
    with path.open(newline="",encoding="utf8") as f:
        return list(csv.DictReader(f))


def test_export_standalone_parquet(monkeypatch,archive,tmp_path):
    output=tmp_path/"standalone.csv"
    _run(monkeypatch,archive/"native"/"behaviour_trials.parquet","--output",output)
    rows=_rows(output)
    assert len(rows)==8 and "response_time_ms" in rows[0]


def test_export_bundle_tables_and_query(monkeypatch,archive,tmp_path):
    canonical=tmp_path/"datasets.csv"
    _run(monkeypatch,archive,"--table","datasets","--output",canonical)
    assert _rows(canonical)[0]["dataset_id"]=="demo-behaviour"
    native=tmp_path/"native.csv"
    _run(monkeypatch,archive,"--table","behaviour_trials","--output",native)
    assert len(_rows(native))==8
    filtered=tmp_path/"filtered.csv"
    _run(monkeypatch,archive,"--sql","SELECT response_time_ms FROM behaviour_trials WHERE response_time_ms > 500 ORDER BY 1","--output",filtered)
    rows=_rows(filtered)
    assert rows and len(rows)<8 and all(float(r["response_time_ms"])>500 for r in rows)


@pytest.mark.parametrize("selector",[
    (),("--table","missing"),("--table","datasets","--sql","SELECT 1"),
    ("--sql","DROP VIEW datasets"),("--sql","SELECT 1; SELECT 2"),
    ("--table","DATASETS"),("--table","datasets; SELECT 1"),
])
def test_invalid_bundle_selectors(monkeypatch,archive,tmp_path,selector):
    output=tmp_path/"invalid.csv"
    with pytest.raises(SystemExit) as err:
        _run(monkeypatch,archive,*selector,"--output",output)
    assert err.value.code==2 and not output.exists()


def test_no_overwrite_and_invalid_file_selectors(monkeypatch,archive,tmp_path):
    output=tmp_path/"existing.csv";output.write_text("keep me")
    with pytest.raises(SystemExit):
        _run(monkeypatch,archive,"--table","datasets","--output",output)
    assert output.read_text()=="keep me"
    with pytest.raises(SystemExit):
        _run(monkeypatch,archive/"native"/"behaviour_trials.parquet","--table","datasets","--output",tmp_path/"invalid.csv")
    assert not (tmp_path/"invalid.csv").exists()
    with pytest.raises(SystemExit):
        _run(monkeypatch,archive,"--table","datasets","--output",tmp_path/"wrong.parquet")
    assert not (tmp_path/"wrong.parquet").exists()


def test_export_omitted_empty_table(monkeypatch,archive,tmp_path):
    import json
    import hard_data
    manifest=json.loads((archive/"manifest.json").read_text())
    name=next(n for n,r in manifest["tables"].items() if r["path"] is None)
    output=tmp_path/"empty.csv"
    _run(monkeypatch,archive,"--table",name,"--output",output)
    with output.open(newline="") as f:
        assert list(csv.reader(f))==[hard_data.SCHEMAS[name].names]
