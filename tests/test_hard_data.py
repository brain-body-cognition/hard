import json
import pyarrow as pa
import pytest
import hard_data

def records(**kwargs):
    return {n:hard_data.table(n,rs) for n,rs in kwargs.items()}

def fixture():
    return records(
        datasets=[dict(dataset_id="d",name="demo")],
        sources=[dict(source_id=s,source_type="dataset" if s=="snapshot" else "other",dataset_id="d" if s!="manifest" else None,access="private",revision="v1") for s in ("snapshot","raw","manifest")],
        dataset_versions=[dict(dataset_version_id="v",dataset_id="d",source_id="snapshot",version="v1")],
        studies=[dict(study_id="study")],
        experiments=[dict(experiment_id="exp",study_id="study")],
        samples=[dict(sample_id="s",study_id="study",experiment_id="exp",n_analysed=1)],
        participants=[dict(dataset_id="d",participant_id="sub-01",age=45.5,sex="female")],
        sessions=[dict(dataset_id="d",participant_id="sub-01",session_id="ses-1")],
        participant_records=[dict(participant_record_id="r",dataset_id="d",participant_id="sub-01"),dict(participant_record_id="unresolved",dataset_id="d")],
        participant_record_keys=[dict(participant_record_key_id="k",participant_record_id="r",dataset_version_id="v",source_namespace="reader",source_record="1",source_id="raw"),
                                 dict(participant_record_key_id="k2",participant_record_id="unresolved",dataset_version_id="v",source_namespace="recording",source_record="1",source_id="raw")],
        sample_members=[dict(sample_id="s",dataset_id="d",participant_id="sub-01")],
        measurements=[dict(measurement_id="raw_m",measurement_kind="acquired",dataset_id="d",name="signal",unit="V"),
                      dict(measurement_id="m",measurement_kind="analysis_definition",study_id="study",experiment_id="exp",name="accuracy",unit="proportion")],
        observation_units=[
            dict(observation_unit_id="run",dataset_id="d",dataset_version_id="v",participant_record_id="r",participant_id="sub-01",session_id="ses-1",experiment_id="exp",unit_kind="run",source_id="raw",native_record_key='{"run":1}'),
            dict(observation_unit_id="trial",dataset_id="d",dataset_version_id="v",parent_observation_unit_id="run",participant_record_id="r",participant_id="sub-01",session_id="ses-1",experiment_id="exp",unit_kind="trial",source_id="raw",native_record_key='{"trial":1}'),
            dict(observation_unit_id="unknown",dataset_id="d",dataset_version_id="v",participant_record_id="unresolved",unit_kind="run",source_id="raw",native_record_key='{"run":2}')],
        time_references=[dict(time_reference_id="clock",observation_unit_id="run",source_id="raw",native_reference_key="t",native_clock_key="device",native_locator="time column",origin_description="first sample",time_unit="s",grid_kind="regular",fs_hz=100.0,time_scale=1.0,time_offset=0.0)],
        events=[dict(event_id="ev",observation_unit_id="trial",onset=2.5,duration=0.5,time_reference_id="clock",source_id="raw")],
        outcomes=[dict(outcome_id="o",measurement_id="m",observation_unit_id="trial",value=1.0,source_id="raw",native_record_key='{"outcome":1}')],
        tasks=[dict(task_id="task",study_id="study",experiment_id="exp")],
        factors=[dict(factor_id="f",study_id="study",experiment_id="exp",task_id="task",factor_name="condition",design_role="within",variable_type="categorical")],
        factor_levels=[dict(level_id="l",factor_id="f",level_label="A",value='"A"')],
        conditions=[dict(condition_id="c",study_id="study",experiment_id="exp",task_id="task",condition_label="A",dataset_id="d")],
        condition_levels=[dict(condition_id="c",level_id="l")],
        assignments=[dict(assignment_id="a",condition_id="c",observation_unit_id="trial",assignment_status="observed",source_id="raw")],
        outcome_links=[dict(outcome_link_id="ol",outcome_id="o",observation_unit_id="trial",assignment_id="a",relation="exposure",source_id="raw"),
                       dict(outcome_link_id="ol2",outcome_id="o",observation_unit_id="run",relation="exposure",source_id="raw")],
        evidence_documents=[dict(evidence_document_id="doc",source_id="raw",hed_schema_version=hard_data.HED_REVISION,payload='{}')],
        evidence_sources=[dict(evidence_document_id="doc",local_source_id="dataset",source_id="raw")],
        assertions=[dict(assertion_id="x",entity_table="participants",entity_key='{"dataset_id":"d","participant_id":"sub-01"}',field_name="age",evidence_document_id="doc",hed_evidence='[{"source":"dataset","where":"age column","quote":""}]',basis="stated",original_value="45.5",status="accepted")]
    )

def change(tables,name,index=0,**patch):
    rows=tables[name].to_pylist();rows[index].update(patch)
    tables[name]=hard_data.table(name,rows)
    return tables

def test_real_semantics_fixture():
    t=hard_data.validate(fixture())
    assert len(t)==48
    assert t["participants"].num_rows==1
    assert t["participant_records"].num_rows==2
    assert t["outcome_links"].num_rows==2
    assert t["outcomes"].num_rows==1
    assert t["events"]["onset"][0].as_py()==2.5
    assert t["measurements"]["study_id"][0].as_py() is None

@pytest.mark.parametrize("name,patch,expected",[
    ("participant_record_keys",{"source_namespace":"recording"},"duplicate key"),
    ("participants",{"participant_id":"reader1"},"unresolved FK"),
    ("sessions",{"session_id":"bad"},"unresolved FK"),
    ("events",{"duration":-1},"invalid duration"),
    ("events",{"observation_unit_id":"unknown"},"event clock"),
    ("observation_units",{"parent_observation_unit_id":"trial"},"cyclic parent"),
    ("time_references",{"fs_hz":None},"regular grid"),
    ("assignments",{"observation_unit_id":None},"missing assignment target"),
    ("outcomes",{"value_text":"yes"},"mutually exclusive"),
    ("outcomes",{"measurement_id":"absent"},"unresolved FK"),
    ("outcome_links",{"observation_unit_id":"unknown"},"assignment context"),
    ("measurements",{"dataset_id":None},"invalid acquired"),
    ("assertions",{"basis":"calculated"},"invalid HED"),
    ("assertions",{"hed_evidence":'[{"source":"missing","where":"x","quote":""}]'},"unresolved HED"),
    ("assertions",{"entity_key":'{"dataset_id":"d","participant_id":"sub-02"}'},"unresolved canonical"),
    ("samples",{"n_analysed":-1},"negative sample count"),
])
def test_invalid(name,patch,expected):
    with pytest.raises(hard_data.ValidationError,match=expected):
        hard_data.validate(change(fixture(),name,**patch))

def test_bids_exact_labels():
    t=records(datasets=[dict(dataset_id="d",name="d")],participants=[dict(dataset_id="d",participant_id="abc")])
    with pytest.raises(hard_data.ValidationError,match="invalid BIDS participant_id"): hard_data.validate(t)

def test_physical_arrow_types():
    t=fixture();t["participants"]=pa.table({"dataset_id":["d"],"participant_id":["sub-01"],"age":[45]})
    with pytest.raises(hard_data.ValidationError,match="Arrow types"): hard_data.validate(t)

def test_explicit_coverage_and_roundtrip(tmp_path):
    t=fixture()
    states={n:"present" if n in t and len(t[n]) else "not_collected" for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    states["publications"]="withheld"
    t=hard_data.release_tables(t,release_id="test",archive_name="test",version="1",distribution="private",manifest_source_id="manifest",coverage=states)
    path=hard_data.write_release(tmp_path/"release",t)
    r=hard_data.read_release(path)
    assert all(r[n].schema.equals(hard_data.SCHEMAS[n]) for n in hard_data.TABLES)
    with hard_data.connect(path) as con:
        assert con.execute("select count(*) from participants").fetchone()==(1,)
        assert con.execute("select count(distinct o.outcome_id) from outcomes o join outcome_links l using(outcome_id)").fetchone()==(1,)
        assert con.execute("select count(*) from publications").fetchone()==(0,)
        assert con.execute("select availability from release_coverage where table_name='publications'").fetchone()==("withheld",)
    with pytest.raises(FileExistsError): hard_data.write_release(path,t)
    p=path/"tables"/"participants.parquet";p.write_bytes(p.read_bytes()+b"changed")
    with pytest.raises(hard_data.ValidationError,match="hash mismatch"): hard_data.read_release(path)

def test_native_hed_exact():
    ev=[{"source":"paper","where":"table 2","quote":""}]
    hard_data.validate_hed(ev,"evidence")
    with pytest.raises(Exception): hard_data.validate_hed([{"source":"paper","locator":"table 2","quote":""}],"evidence")

def test_bids_case_collision():
    t=records(datasets=[dict(dataset_id="d",name="d")],participants=[dict(dataset_id="d",participant_id="sub-A"),dict(dataset_id="d",participant_id="sub-a")])
    with pytest.raises(hard_data.ValidationError,match="case collision"): hard_data.validate(t)

def test_bids_tsv_privacy_and_scope():
    t=hard_data.validate(change(fixture(),"participants",age=97.5))
    assert t["participants"]["age"][0].as_py()==97.5
    assert hard_data.bids_participants_tsv(t["participants"],"d")=="participant_id\tage\tsex\thandedness\nsub-01\t89\tfemale\tn/a\n"
    assert hard_data.bids_sessions_tsv(t["sessions"],"d","sub-01")=="session_id\nses-1\n"

def test_coverage_rejects_rows_marked_withheld(tmp_path):
    t=fixture()
    states={n:"present" if n in t and len(t[n]) else "not_collected" for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    states["participants"]="withheld"
    t=hard_data.release_tables(t,release_id="test",archive_name="test",version="1",distribution="private",manifest_source_id="manifest",coverage=states)
    with pytest.raises(hard_data.ValidationError,match="has rows but is withheld"):
        hard_data.write_release(tmp_path/"release",t)

def test_high_cardinality_assertion_target():
    t=change(fixture(),"assertions",entity_table="observation_units",
             entity_key='{"observation_unit_id":"trial"}',field_name="unit_kind")
    hard_data.validate(t)
    with pytest.raises(hard_data.ValidationError,match="unresolved canonical"):
        hard_data.validate(change(t,"assertions",entity_key='{"observation_unit_id":"absent"}'))

def test_high_cardinality_native_key_validation():
    with pytest.raises(hard_data.ValidationError,match="invalid JSON"):
        hard_data.validate(change(fixture(),"outcomes",native_record_key="not json"))


def test_sparse_manifest_and_legacy_physical_empty(tmp_path):
    import pyarrow.parquet as pq
    t=fixture()
    states={n:"present" if n in t and len(t[n]) else "unavailable" for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    states.update(publications="withheld",results="present")
    t=hard_data.release_tables(t,release_id="sparse",archive_name="test",version="1",distribution="private",manifest_source_id="manifest",coverage=states)
    p=hard_data.write_release(tmp_path/"bundle",t)
    m=json.loads((p/"manifest.json").read_text())
    assert len(m["tables"])==len(hard_data.TABLES)
    assert len(list((p/"tables").glob("*.parquet")))==sum(bool(len(x)) for x in t.values())
    for n in ("publications","results","populations"):
        assert m["tables"][n]=={"path":None,"rows":0,"sha256":None}
        assert hard_data.read_release(p)[n].schema==hard_data.SCHEMAS[n]
    with hard_data.connect(p) as c:
        assert c.execute("SELECT table_name,availability FROM release_coverage WHERE table_name IN ('publications','results','populations') ORDER BY 1").fetchall()==[("populations","unavailable"),("publications","withheld"),("results","present")]
        assert c.execute("SELECT count(*) FROM participants LEFT JOIN publications ON false").fetchone()==(1,)
        assert c.execute("SELECT count(*) FROM results").fetchone()==(0,)
    f=p/"tables"/"participants.parquet"
    f.unlink()
    with pytest.raises(hard_data.ValidationError,match="missing declared physical file"):
        hard_data.read_release(p,verify=False)
    pq.write_table(t["participants"],f)
    m["tables"]["participants"]["sha256"]=hard_data.file_sha256(f)
    rel="tables/results.parquet"; f=p/rel; pq.write_table(t["results"],f)
    m["tables"]["results"]={"path":rel,"rows":0,"sha256":hard_data.file_sha256(f)}
    (p/"manifest.json").write_text(json.dumps(m))
    assert len(hard_data.read_release(p)["results"])==0
    with hard_data.connect(p) as c:
        assert c.execute("SELECT count(*) FROM results").fetchone()==(0,)
    m["tables"]["participants"]={"path":None,"rows":1,"sha256":None}
    (p/"manifest.json").write_text(json.dumps(m))
    with pytest.raises(hard_data.ValidationError,match="invalid omitted table"):
        hard_data.read_release(p,verify=False)
