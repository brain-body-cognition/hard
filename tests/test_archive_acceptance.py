import importlib.util
import json
from pathlib import Path
import pytest
import hard_data
import pyarrow as pa
import pyarrow.parquet as pq
from test_hard_data import fixture

spec=importlib.util.spec_from_file_location("archive_acceptance",
    Path(__file__).parents[1]/"tools"/"verify_archive_pair.py")
acceptance=importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)

def bundle(tmp_path, archive):
    t=fixture()
    states={n:"present" if n in t and len(t[n]) else "not_collected"
            for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    t=hard_data.release_tables(t,release_id=archive,archive_name=archive,version="1",
          distribution="private",manifest_source_id="manifest",coverage=states)
    path=hard_data.write_release(tmp_path/archive,t)
    (path/'domain').mkdir()
    pq.write_table(pa.table({'observation_unit_id':pa.array(['trial'],type=pa.string()),'native_measure':[1.0]}),path/'domain'/'fixture.parquet')
    hard_data.write_native_manifest(path,{'fixture':'domain/fixture.parquet'})
    return path

def metrics(path,after):
    Path(path).write_text(json.dumps({
       "baseline_revision":"fixture-baseline","migration_revision":"fixture-migration",
       "hard_data_schema_fingerprint":hard_data.SCHEMA_FINGERPRINT,"hard_data_source_revision":"fixture-core-pin",
       "metrics":[{"name":"n", "unit":"records","kind":"count",
                   "source":"fixture only", "before":1,"after":after},
                  {"name":"mean", "unit":"seconds","kind":"numeric",
                   "source":"fixture only", "before":1.0,"after":1.0000001,
                   "atol":0.000001,"rtol":0.0}]}))

def test_same_common_queries_and_metric_gate(tmp_path):
    hera=bundle(tmp_path,"hera");harp=bundle(tmp_path,"harp")
    hm=tmp_path/"hera.json";pm=tmp_path/"harp.json"
    metrics(hm,1);metrics(pm,1)
    result=acceptance.verify_pair(hera,harp,hm,pm)
    assert result["passed"]
    for report in result["archives"].values():
        assert report["queries"]["source_records"][0]["unresolved_records"]==1
        assert report["queries"]["outcomes"][0]["n_unique_outcomes"]==1
        assert report["queries"]["outcomes"][0]["n_exposure_links"]==2
        assert report["queries"]["outcomes"][0]["n_unresolved_assignments"]==1
    metrics(pm,2)
    assert not acceptance.verify_pair(hera,harp,hm,pm)["passed"]

def test_count_metrics_cannot_silently_round():
    with pytest.raises(ValueError,match="integers"):
        acceptance.compare_scientific_metrics([dict(name="n",kind="count",source="test",unit="rows",before=1,after=1.0)])

def test_distributed_report_requires_same_core_pin(tmp_path):
    hera=bundle(tmp_path,"hera");harp=bundle(tmp_path,"harp")
    hm=tmp_path/"hera.json";pm=tmp_path/"harp.json"
    metrics(hm,1);metrics(pm,1)
    h=acceptance.inspect_archive(hera,hm);p=acceptance.inspect_archive(harp,pm)
    assert acceptance.combine_reports(h,p)["passed"]
    p["hard_data_source_revision"]="different-core"
    with pytest.raises(AssertionError,match="source revision"):
        acceptance.combine_reports(h,p)
