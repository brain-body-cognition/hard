import json
import math
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import hard_data
from test_hard_data import fixture


def rows():
    return {n:t.to_pylist() for n,t in fixture().items()}


def typed(rs):
    return {n:hard_data.table(n,x) for n,x in rs.items()}


def build(rs,path):
    t=typed(rs)
    coverage={n:"present" if len(t.get(n,hard_data.empty_table(n))) else "not_collected"
              for n in hard_data.TABLES if n not in {"releases","release_coverage"}}
    t=hard_data.release_tables(t,release_id="test-provenance",archive_name="test",
                         version="1",distribution="private",
                         manifest_source_id="manifest",coverage=coverage)
    path=hard_data.write_release(path,t)
    (path/"native").mkdir()
    return path


def source(builder,**kwargs):
    args=dict(entity_table="signals",field_name="value",source_id="raw",
              where="raw.csv: value",origin="source_recorded",scope={"channel":"a"})
    args.update(kwargs)
    return hard_data.declare_source_field(builder,**args)


def test_provenance_native_roundtrip(tmp_path):
    rs=rows();b=hard_data.ProvenanceBuilder(rs)
    assert source(b)==source(b)
    hard_data.declare_source_field(b,entity_table="signals",field_name="from_author",
        source_id="raw",where="source data dictionary",origin="source_derived")
    did=hard_data.declare_derivation(b,activity_type="harmonised",entity_table="signals",
        fields=["value"],scope={"channel":"a"},inputs=[{"source_id":"raw","locator":"raw.csv: voltage_mV"}],
        software="adapter",software_version="1",parameters={"rule":"mV / 1000"})
    assert hard_data.declare_derivation(b,activity_type="harmonised",entity_table="signals",
        fields="value",scope={"channel":"a"},inputs=[{"source_id":"raw","locator":"raw.csv: voltage_mV"}],
        software="adapter",software_version="1",parameters={"rule":"mV / 1000"})==did
    hard_data.declare_derivation(b,activity_type="derived",entity_table="signals",
        fields="absolute",inputs=[{"source_id":"raw","locator":"raw.csv: voltage_mV",
                                   "selection":{"field":"voltage_mV"}}],
        software="adapter",software_version="1",parameters={"rule":"abs(value)"})
    key={"row":2}
    hard_data.declare_source_field(b,entity_table="signals",field_name="value",
        key=key,origin="correction_evidence",source_id="raw",where="source erratum row 2",
        original_value=-999)
    hard_data.declare_derivation(b,activity_type="corrected",entity_table="signals",fields="value",
        key=key,inputs=[{"source_id":"raw","locator":"raw.csv: row 2"}],
        parameters={"reason":"sentinel withheld"},software="adapter",software_version="1")
    assert len([r for r in rs["assertions"] if r.get("method")=="source_recorded"])==1
    path=build(rs,tmp_path/"release")
    # Common release may be constructed first; the final bundle must have the native manifest.
    with pytest.raises(hard_data.ValidationError,match="native manifest"):
        hard_data.connect(path)
    pq.write_table(pa.table({"row":[1,2],"channel":["a","a"],"value":[.003,None],
                             "from_author":[.5,.6],"absolute":[.003,None]}),
                   path/"native"/"signals.parquet")
    hard_data.write_native_manifest(path,{"signals":"native/signals.parquet"})
    with hard_data.connect(path) as db:
        result=db.execute("SELECT DISTINCT category FROM field_provenance ORDER BY category").fetchall()
        assert result==[("corrected",),("correction_evidence",),("derived",),("harmonised",),
                        ("source_derived",),("source_recorded",)]
        assert db.execute("""
            SELECT p.original_value,s.value FROM field_provenance p JOIN signals s
            ON s.row=CAST(json_extract(p.entity_key,'$.row') AS BIGINT)
            WHERE p.category='correction_evidence'
        """).fetchall()==[("-999",None)]
        assert db.execute("SELECT count(*) FROM signals").fetchone()==(2,)
        assert db.execute("SELECT count(*) FROM derivations WHERE activity_type='harmonised'").fetchone()==(1,)


@pytest.mark.parametrize("scope,match",[
    ({"unknown":"a"},"unknown scope column"),
    ({"channel":"absent"},"unresolved"),
    ({"channel":55},"invalid selector type"),
])
def test_native_scope_validation(tmp_path,scope,match):
    rs=rows();source(rs,scope=scope)
    path=build(rs,tmp_path/"release")
    pq.write_table(pa.table({"channel":["a"],"value":[1.]}),path/"native"/"signals.parquet")
    with pytest.raises(hard_data.ValidationError,match=match):
        hard_data.write_native_manifest(path,{"signals":"native/signals.parquet"})


def test_canonical_scope_and_corrections():
    rs=rows()
    hard_data.declare_source_field(rs,entity_table="observation_units",field_name="unit_kind",
        source_id="raw",where="study protocol",origin="source_recorded",scope={"dataset_id":"d"})
    hard_data.validate(typed(rs))
    hard_data.declare_derivation(rs,entity_table="participants",fields="age",activity_type="corrected",
        key={"dataset_id":"d","participant_id":"sub-01"},inputs=[{"source_id":"raw"}],
        parameters={"reason":"wrong source value"})
    with pytest.raises(hard_data.ValidationError,match="correction lacks"):
        hard_data.validate(typed(rs))
    hard_data.declare_source_field(rs,entity_table="participants",field_name="age",
        source_id="raw",where="source table erratum",origin="correction_evidence",
        key={"dataset_id":"d","participant_id":"sub-01"},original_value=None)
    hard_data.validate(typed(rs))


def test_invalid_source_claims():
    with pytest.raises(ValueError,match="exact key"):
        source({},origin="correction_evidence",original_value=2)
    with pytest.raises(ValueError,match="stated or inferred"):
        source({},basis="assumed")
    with pytest.raises(ValueError,match="scalar"):
        hard_data.scope_key(bad=[1,2])
    with pytest.raises(ValueError,match="scalar"):
        hard_data.scope_key(bad=math.nan)
