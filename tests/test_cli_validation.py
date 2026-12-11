import importlib.util
from pathlib import Path
import sys
import pytest
import hard_data
from hard_data.cli import main

def test_cli_validates_native_and_declared_source(tmp_path,monkeypatch,capsys):
    p=Path(__file__).parents[1]/"examples"/"behavioural_archive.py"
    spec=importlib.util.spec_from_file_location("behavioural_archive",p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    root=m.build(tmp_path/"choice")
    monkeypatch.setattr(sys,"argv",["hard-data","validate",str(root)])
    main()
    assert "48 common relations, 1 native relations, 2 declared local source receipts" in capsys.readouterr().out
    source=root/"sources"/"behaviour_protocol.json"
    source.write_text("changed")
    with pytest.raises(hard_data.ValidationError,match="Declared local source receipts"):
        main()

def test_declared_native_asset_receipt(tmp_path):
    from test_hard_data import fixture
    import pyarrow as pa
    import pyarrow.parquet as pq
    tables=fixture()
    states={n:"present" if n in tables and len(tables[n]) else "not_collected"
        for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    tables=hard_data.release_tables(tables,release_id="test",archive_name="test",version="1",distribution="private",
        manifest_source_id="manifest",coverage=states)
    root=hard_data.write_release(tmp_path/"archive",tables)
    (root/"native").mkdir()
    pq.write_table(pa.table({"observation_unit_id":["trial"],"domain_value":[2.0]}),root/"native"/"signal.parquet")
    asset=root/"native"/"associated.bin";asset.write_bytes(b"example")
    receipt=hard_data.file_receipt(asset,relative_to=root)
    hard_data.write_native_manifest(root,{"signal":"native/signal.parquet"},metadata={"asset_receipts":[receipt]})
    hard_data.read_native_manifest(root)
    asset.write_bytes(b"changed")
    with pytest.raises(hard_data.ValidationError,match="Declared local asset receipts"):
        hard_data.read_native_manifest(root)
