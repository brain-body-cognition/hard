"""Illustrative source-to-archive workflow for an independent research lab.

The eight trial rows are synthetic tutorial data, not empirical evidence.
Run: python examples/behavioural_archive.py --dataset choice --source-dir examples/data --output choice-archive
"""
from pathlib import Path
import shutil
import math
import json
from statistics import mean
import pyarrow as pa
import pyarrow.csv as csv
import hard_data
from hard_data.ingestion import ingest_source, ingest_cli, source_inventory

def build(output, source_dir=None):
    source_dir=Path(source_dir) if source_dir is not None else Path(__file__).with_name("data")
    return ingest_source(source_dir, output, _build)

def _build(source_dir, work, output):
    original_inventory=source_inventory(source_dir)
    inputs=source_dir/"behaviour_trials.tsv"
    protocol=source_dir/"behaviour_protocol.json"
    raw=csv.read_csv(inputs,parse_options=csv.ParseOptions(delimiter="\t"),
                    convert_options=csv.ConvertOptions(column_types={"participant":pa.string()}))
    registry=hard_data.SourceRegistry()
    dataset_id="demo-behaviour";revision="tutorial-v1"
    study_id=hard_data.stable_id("study",dataset_id,"choice")
    experiment_id=hard_data.stable_id("experiment",study_id,"1")
    version_id=hard_data.stable_id("dataset-version",dataset_id,revision)
    source_id=registry.register("dataset_file","sources/behaviour_trials.tsv",
        access="private",dataset_id=dataset_id,revision=revision,
        sha256=hard_data.file_sha256(inputs),licence="synthetic tutorial data")
    protocol_id=registry.register("protocol","sources/behaviour_protocol.json",
        access="private",dataset_id=dataset_id,revision=revision,
        sha256=hard_data.file_sha256(protocol),licence="synthetic tutorial data")
    snapshot_id=registry.register("dataset_snapshot","illustrative tutorial dataset",
        access="private",dataset_id=dataset_id,revision=revision)
    manifest_id=registry.register("manifest","manifest.json",access="private",revision=revision)
    publication_id="demo-behaviour-tutorial"
    citation_id=registry.register("publication","sources/behaviour_protocol.json",access="private",
        dataset_id=dataset_id,publication_id=publication_id,revision=revision)
    code_id=registry.register("code","examples/behavioural_archive.py",access="private",
        sha256=hard_data.file_sha256(__file__))
    citation={"id":publication_id,"type":"dataset","title":"Illustrative choice experiment (synthetic tutorial data)","version":"1","author":[{"literal":"HaRD tutorial"}]}
    rows={
        "datasets":[dict(dataset_id=dataset_id,name="Illustrative choice task")],
        "dataset_versions":[dict(dataset_version_id=version_id,dataset_id=dataset_id,source_id=snapshot_id,version=revision)],
        "sources":registry.rows,
        "publications":[dict(publication_id=publication_id,title=citation["title"],citation=json.dumps(citation))],
        "source_links":[dict(from_source_id=s,to_source_id=snapshot_id,relation="IsPartOf") for s in (source_id,protocol_id)] + [dict(from_source_id=snapshot_id,to_source_id=citation_id,relation="References")],
        "studies":[dict(study_id=study_id,title="Illustrative choice task")],
        "study_sources":[dict(study_id=study_id,source_id=s,relation="IsDescribedBy" if s==protocol_id else "IsDerivedFrom") for s in (source_id,protocol_id)],
        "experiments":[dict(experiment_id=experiment_id,study_id=study_id,experiment_label="1",design="Within-participant comparison")],
    }
    sample_id=hard_data.stable_id("sample",study_id,"observed")
    participants=sorted(set(raw["participant"].to_pylist()))
    rows["samples"]=[dict(sample_id=sample_id,study_id=study_id,experiment_id=experiment_id,n_analysed=len(participants),unit_of_analysis="participant")]
    rows["participants"]=[dict(dataset_id=dataset_id,participant_id="sub-"+p) for p in participants]
    record_ids={p:hard_data.stable_id("record",dataset_id,revision,"participant",p) for p in participants}
    rows["participant_records"]=[dict(dataset_id=dataset_id,participant_record_id=rid,participant_id="sub-"+p) for p,rid in record_ids.items()]
    rows["participant_record_keys"]=[dict(participant_record_key_id=hard_data.stable_id("key",version_id,"participant",p),
       participant_record_id=rid,dataset_version_id=version_id,source_namespace="participant",
       source_record=p,source_person=p,source_id=source_id) for p,rid in record_ids.items()]
    rows["sample_members"]=[dict(sample_id=sample_id,dataset_id=dataset_id,participant_id="sub-"+p) for p in participants]
    factor_id=hard_data.stable_id("factor",experiment_id,"congruency")
    rows["factors"]=[dict(factor_id=factor_id,study_id=study_id,experiment_id=experiment_id,
        factor_name="congruency",design_role="within",variable_type="categorical")]
    levels=sorted(set(raw["condition"].to_pylist()))
    condition_ids={v:hard_data.stable_id("condition",experiment_id,v) for v in levels}
    level_ids={v:hard_data.stable_id("level",factor_id,v) for v in levels}
    rows["factor_levels"]=[dict(factor_id=factor_id,level_id=level_ids[v],level_label=v,value=hard_data.canonical_json(v)) for v in levels]
    rows["conditions"]=[dict(condition_id=cid,study_id=study_id,experiment_id=experiment_id,
        dataset_id=dataset_id,condition_label=v,source_condition=v) for v,cid in condition_ids.items()]
    rows["condition_levels"]=[dict(condition_id=condition_ids[v],level_id=level_ids[v]) for v in levels]
    rows["measurements"]=[dict(measurement_id=hard_data.stable_id("measurement",dataset_id,name),
        measurement_kind="acquired",dataset_id=dataset_id,name=name,unit=unit,
        observation_grain="trial") for name,unit in (("response_time_ms","ms"),("correct","source 0/1"))]
    rows["measurement_sources"]=[dict(mapping_id=hard_data.stable_id("mapping",m["measurement_id"],source_id),
       measurement_id=m["measurement_id"],source_id=source_id,native_table="behaviour_trials",
       native_field=m["name"],source_unit=m["unit"]) for m in rows["measurements"]]
    rows["measurements"].append(dict(measurement_id=hard_data.stable_id("measurement",study_id,"log_response_time_s"),
        measurement_kind="analysis_definition",study_id=study_id,experiment_id=experiment_id,
        name="log_response_time_s",unit="1",observation_grain="trial",
        transform="natural log of latency relative to one second"))
    rows["observation_units"]=[];rows["assignments"]=[];native=[]
    for index,r in enumerate(raw.to_pylist(),start=1):
        uid=hard_data.stable_id("trial",dataset_id,revision,index)
        cid=condition_ids[r["condition"]];rid=record_ids[r["participant"]]
        rows["observation_units"].append(dict(observation_unit_id=uid,dataset_version_id=version_id,
            dataset_id=dataset_id,participant_record_id=rid,participant_id="sub-"+r["participant"],
            experiment_id=experiment_id,unit_kind="trial",source_id=source_id,
            native_record_key=hard_data.canonical_json({"source_row":index})))
        rows["assignments"].append(dict(assignment_id=hard_data.stable_id("assignment",uid,cid),
            condition_id=cid,observation_unit_id=uid,participant_record_id=rid,
            assignment_status="observed",source_id=source_id))
        native.append(dict(observation_unit_id=uid,condition_id=cid,participant_record_id=rid,
            dataset_id=dataset_id,source_id=source_id,source_row=index,
            stimulus=r["stimulus"],response_time_ms=r["response_time_ms"],correct=r["correct"],
            log_response_time_s=math.log(r["response_time_ms"]/1000)))
    # Source claims and our transformations are separate from scientific rows.
    provenance=hard_data.ProvenanceBuilder(rows)
    scope={"dataset_id":dataset_id}
    for field,origin in (("response_time_ms","source_recorded"),("correct","source_derived"),
                         ("stimulus","source_recorded")):
        hard_data.declare_source_field(provenance,entity_table="behaviour_trials",field_name=field,
            scope=scope,source_id=source_id,where=f"behaviour_trials.tsv: {field} column",origin=origin)
    hard_data.declare_derivation(provenance,activity_type="harmonised",entity_table="participants",
        fields="participant_id",scope=scope,inputs=[{"source_id":source_id,
            "locator":"behaviour_trials.tsv: participant column"}],software="HaRD behaviour example",
        software_version="1",parameters={"rule":"prefix source participant key with sub-"})
    hard_data.declare_derivation(provenance,activity_type="derived",entity_table="behaviour_trials",
        fields="log_response_time_s",scope=scope,inputs=[{"source_id":source_id,
            "locator":"behaviour_trials.tsv: response_time_ms column"}],software="HaRD behaviour example",
        software_version="1",parameters={"rule":"natural log of latency in seconds"})
    for field,desc,unit in (("response_time_ms","Response latency","ms"),
                            ("correct","Original source-coded 0/1 accuracy","1"),
                            ("log_response_time_s","Natural log of latency in seconds","1")):
        hard_data.define_field(provenance,dataset_id=dataset_id,entity_table="behaviour_trials",
            field_name=field,source_id=protocol_id,description=desc,units=unit)
    # Save a calculated result alongside the observations from which it arose.
    # This example's protocol defines a within-person contrast on correct trials.
    by_person={p:{v:[] for v in levels} for p in participants}
    for r in raw.to_pylist():
        if r["correct"]==1:
            by_person[r["participant"]][r["condition"]].append(r["response_time_ms"])
    paired=[p for p, cells in by_person.items() if all(cells[v] for v in levels)]
    differences=[mean(by_person[p]["incongruent"])-mean(by_person[p]["congruent"]) for p in paired]
    result_sample=hard_data.stable_id("sample",sample_id,"paired-correct")
    measurement=hard_data.stable_id("measurement",study_id,"mean_correct_latency_ms")
    contrast_id=hard_data.stable_id("contrast",experiment_id,"congruency-cost")
    derivation_id=hard_data.stable_id("derivation",code_id,source_id,"mean-correct-paired")
    writer=hard_data.ResultWriter(rows)
    writer.add("samples",sample_id=result_sample,study_id=study_id,experiment_id=experiment_id,
        parent_sample_id=sample_id,n_analysed=len(paired),unit_of_analysis="participant")
    for p in paired:
        writer.add("sample_members",sample_id=result_sample,dataset_id=dataset_id,participant_id="sub-"+p)
    writer.add("measurements",measurement_id=measurement,measurement_kind="analysis_definition",
        study_id=study_id,experiment_id=experiment_id,name="mean_correct_latency_ms",unit="ms",
        observation_grain="participant_condition",transform="mean response time in milliseconds on correct trials")
    writer.add("contrasts",contrast_id=contrast_id,study_id=study_id,experiment_id=experiment_id,
        measurement_id=measurement,contrast_name="Congruency cost",
        contrast_type="contrast",orientation="Incongruent minus congruent")
    for i,(v,coefficient) in enumerate((("congruent",-1),("incongruent",1))):
        writer.add("contrast_terms",contrast_id=contrast_id,term_order=i,term_label=v,
                   condition_id=condition_ids[v],coefficient=coefficient)
    writer.add("derivations",derivation_id=derivation_id,activity_type="derived",code_source_id=code_id,
        software="Python statistics.mean",parameters=hard_data.canonical_json(
            {"selection":"correct trials; paired participants","aggregation":"mean within person and condition"}))
    writer.add("derivation_inputs",input_id=derivation_id+":data",derivation_id=derivation_id,
        source_id=source_id,locator="behaviour_trials.tsv")
    writer.result(alias="congruency-cost",measurement_id=measurement,sample_id=result_sample,
        contrast_id=contrast_id,derivation_id=derivation_id,estimation_parameter="mean_difference",
        estimate_scale="linear",
        statistics=[hard_data.statistic("estimate",mean(differences),unit="ms"),
                    hard_data.statistic("n",len(paired),count_unit="participant")])
    tables=writer.tables()
    coverage={name:"present" if name in tables and len(tables[name]) else "not_collected"
        for name in hard_data.TABLES if name not in ("releases","release_coverage")}
    tables=hard_data.release_tables(tables,release_id="demo-1",archive_name="Behaviour example",
        version="1",distribution="private",manifest_source_id=manifest_id,
        revision=revision,coverage=coverage)
    root=hard_data.write_release(output,tables)
    schema=pa.schema([("observation_unit_id",pa.string()),("condition_id",pa.string()),
        ("participant_record_id",pa.string()),("dataset_id",pa.string()),("source_id",pa.string()),
        ("source_row",pa.int64()),("stimulus",pa.string()),("response_time_ms",pa.int64()),("correct",pa.int64()),("log_response_time_s",pa.float64())])
    specialist=pa.Table.from_pylist(native,schema=schema)
    hard_data.write_parquet_batches(root/"native"/"behaviour_trials.parquet",specialist.to_batches(),schema)
    (root/"sources").mkdir()
    for p in (inputs,protocol): shutil.copyfile(p,root/"sources"/p.name)
    receipts=[hard_data.file_receipt(root/"sources"/p.name,relative_to=root) for p in (inputs,protocol)]
    hard_data.verify_file_receipts(root,receipts)
    if source_inventory(source_dir) != original_inventory:
        raise ValueError("Original files changed during ingestion")
    hard_data.write_native_manifest(root,{"behaviour_trials":"native/behaviour_trials.parquet"},
        metadata={"source_receipts":receipts})
    return root

def ingest(dataset, source_dir, output):
    if dataset != "choice":
        raise ValueError(f"Unknown behavioural dataset: {dataset}")
    path=build(output, source_dir)
    with hard_data.connect(path) as db:
        print(db.execute(Path(__file__).with_name("behaviour_congruency.sql").read_text()).fetchall())
        print(hard_data.citations(db, "demo-behaviour"))
        print(hard_data.selected_values(hard_data.read_release(path),{"cost":{"alias":"congruency-cost","fields":["estimate","n"],"decimals":1}}))
    return path


if __name__=="__main__":
    ingest_cli(ingest, description=__doc__,
               plan=lambda: "choice: synthetic choice task (behaviour_trials.tsv and behaviour_protocol.json)")
