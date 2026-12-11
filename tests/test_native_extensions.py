import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import hard_data
from test_hard_data import fixture

def bundle(tmp_path):
    t=fixture()
    states={n:"present" if n in t and len(t[n]) else "not_collected" for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    t=hard_data.release_tables(t,release_id="test",archive_name="test",version="1",distribution="private",manifest_source_id="manifest",coverage=states)
    path=hard_data.write_release(tmp_path/"release",t);(path/"native").mkdir()
    return path

def test_native_manifest_and_shared_query(tmp_path):
    path=bundle(tmp_path)
    p=path/"native"/"signal.parquet"
    pq.write_table(pa.table({"observation_unit_id":pa.array(["trial"],type=pa.string()),"domain_value":[1.2]}),p)
    m=hard_data.write_native_manifest(path,{"signal":"native/signal.parquet"},metadata={"source":"fixture"})
    assert m["tables"]["signal"]["common_links"]==[{"table":"observation_units","columns":["observation_unit_id"]}]
    with hard_data.connect(path) as con:
        assert con.execute("select count(*) from signal join observation_units using(observation_unit_id)").fetchone()==(1,)
    assert hard_data.read_native_manifest(path)==m
    with pytest.raises(FileExistsError):hard_data.write_native_manifest(path,{"signal":"native/signal.parquet"})
    p.write_bytes(p.read_bytes()+b"changed")
    with pytest.raises(hard_data.ValidationError):hard_data.read_native_manifest(path)

@pytest.mark.parametrize("fieldtype,value,error",[
    (pa.large_string(),"trial","type differs"),
    (pa.string(),"absent","unresolved native common FK"),
])
def test_native_shared_field_must_match_contract(tmp_path,fieldtype,value,error):
    path=bundle(tmp_path)
    pq.write_table(pa.table({"observation_unit_id":pa.array([value],type=fieldtype)}),path/"native"/"signal.parquet")
    with pytest.raises(hard_data.ValidationError,match=error):
        hard_data.write_native_manifest(path,{"signal":"native/signal.parquet"})

def test_native_participant_requires_dataset_scope(tmp_path):
    path=bundle(tmp_path)
    pq.write_table(pa.table({"participant_id":["sub-01"]}),path/"native"/"signal.parquet")
    with pytest.raises(hard_data.ValidationError,match="requires canonical dataset_id"):
        hard_data.write_native_manifest(path,{"signal":"native/signal.parquet"})
