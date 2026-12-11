# Writing your first adapter

Suppose your lab has collected reaction times in a task with congruent and incongruent stimuli. You want to compare response speed across conditions, and eventually combine your study with experiments from other labs. The observations alone are not sufficient: you also need to know which trials belong to each person, which conditions they performed and what the recorded measures mean.

A HaRD adapter reads your original files and maps this information into a shared research archive. You retain the characteristics of your experiment while its scientific context becomes accessible through the same tables as other datasets.

[How much metadata should I provide?](metadata-guidance.md) explains how to start with a small experiment and enrich its description for later reuse.

This tutorial uses a small, synthetic teaching experiment with two participants and eight trials. Both participants completed both conditions. The example calculates their average reaction-time difference on correct trials.

## 1. Run the example

From a checkout of HaRD, install the package and build the example archive:

```bash
python -m pip install .
python examples/behavioural_archive.py --dataset choice --source-dir examples/data --output choice-archive
hard-data validate ./choice-archive
```

The example prints a mean within-participant congruency cost of **125 ms**, a structured citation identifying the synthetic dataset, and the saved result ready for a report. The values are invented for teaching.

[Complete adapter](../examples/behavioural_archive.py) · [Trial data](../examples/data/behaviour_trials.tsv) · [Experiment protocol](../examples/data/behaviour_protocol.json)

The following sections explain the code in that adapter. The snippets use the variables established in the complete example.

## 2. Read and register the original data

The experiment's original TSV contains:

| participant | condition | stimulus | response_time_ms | correct |
|---|---|---|---:|---:|
| 01 | congruent | A | 430 | 1 |
| 01 | incongruent | B | 560 | 1 |
| 02 | congruent | C | 470 | 1 |
| 02 | incongruent | D | 620 | 0 |

Read these with your usual Python tools. Here we use Arrow and tell it that participant labels are strings so leading zeroes are preserved.

```python
import math
import pyarrow as pa
import pyarrow.csv as csv
import hard_data

raw = csv.read_csv(
    inputs,
    parse_options=csv.ParseOptions(delimiter="\t"),
    convert_options=csv.ConvertOptions(column_types={"participant": pa.string()}),
)
```

Register the original data file and protocol. The source ID will follow the observations into the archive, so a researcher can trace them back to the actual source.

```python
registry = hard_data.SourceRegistry()
source_id = registry.register(
    "dataset_file", "sources/behaviour_trials.tsv",
    access="private", dataset_id=dataset_id, revision=revision,
    sha256=hard_data.file_sha256(inputs), licence="synthetic tutorial data",
)
```

For real data, record the actual source revision, licence and access conditions. A DOI or repository URL can be registered as the source locator. Keep a receipt for local original files, and include them in distributions only when their terms permit it.

## 3. Describe the experiment

The example creates a dataset and its version, a study, an experiment and a sample. The study and sample need not correspond one-to-one with source files. Each experiment may have a different design or group of participants.

```python
rows["experiments"] = [
    dict(experiment_id=experiment_id, study_id=study_id,
         experiment_label="1", design="Within-participant comparison")
]
rows["samples"] = [
    dict(sample_id=sample_id, study_id=study_id,
         experiment_id=experiment_id, n_analysed=len(participants),
         unit_of_analysis="participant")
]
```

The sample's participant labels receive dataset-scoped BIDS-style identifiers such as `sub-01`. The source participant records retain the original label `01`, the exact dataset version and source file. This matters when separate datasets use the same labels.

The protocol establishes one within-participant factor, congruency. The factor has two levels, congruent and incongruent, and each condition specifies its factor level.

```python
rows["factors"] = [
    dict(factor_id=factor_id, study_id=study_id,
         experiment_id=experiment_id, factor_name="congruency",
         design_role="within", variable_type="categorical")
]
rows["condition_levels"] = [
    dict(condition_id=condition_ids[v], level_id=level_ids[v])
    for v in levels
]
```

Each acquired measurement has its own definition. Here response latency is in milliseconds and accuracy is coded 0/1, both at trial grain. The measurement-source mapping identifies the original column that supplies each value.

If your dataset has missing metadata, leave nullable fields unknown and describe the available source evidence. For instance, a source record can remain unlinked to a verified participant if its identity is unresolved; an observed condition assignment does not establish that the trial was randomly assigned.

## 4. Preserve the observations

A trial is an observation unit. The adapter records its participant, experiment, source file and row number in the common table, and its observed condition in the assignments table.

```python
rows["observation_units"].append(
    dict(observation_unit_id=uid, dataset_version_id=version_id,
         dataset_id=dataset_id, participant_record_id=rid,
         participant_id="sub-" + r["participant"],
         experiment_id=experiment_id, unit_kind="trial",
         source_id=source_id,
         native_record_key=hard_data.canonical_json({"source_row": index}))
)
```

The reaction time, accuracy and stimulus remain in a specialist table called `behaviour_trials`. It uses the same observation-unit, participant-record, dataset and source identifiers to link to the common tables.

```python
native.append(
    dict(observation_unit_id=uid, condition_id=cid,
         participant_record_id=rid, dataset_id=dataset_id,
         source_id=source_id, source_row=index,
         stimulus=r["stimulus"],
         response_time_ms=r["response_time_ms"], correct=r["correct"],
         log_response_time_s=math.log(r["response_time_ms"] / 1000))
)
```

This separation is useful: another behavioural experiment might contain confidence ratings or multiple response times; a physiology experiment might contain continuous recordings. Each can define the specialist columns it needs without inventing its own representation for studies, participants, conditions or provenance.

## 5. Record what the source measured and what you calculated

The original response latency and source-coded accuracy are retained. The log latency is a new calculation at the same trial grain. Participant labels are also harmonised into the shared identifiers. Define these once for the relevant dataset and field.

```python
p = hard_data.ProvenanceBuilder(rows)
hard_data.declare_source_field(
    p, entity_table="behaviour_trials", field_name="response_time_ms",
    scope={"dataset_id": dataset_id}, source_id=source_id,
    where="behaviour_trials.tsv: response_time_ms column", origin="source_recorded",
)
hard_data.declare_derivation(
    p, activity_type="derived", entity_table="behaviour_trials",
    fields="log_response_time_s", scope={"dataset_id": dataset_id},
    inputs=[{"source_id": source_id,
             "locator": "behaviour_trials.tsv: response_time_ms column"}],
    software="HaRD behaviour example", software_version="1",
    parameters={"rule": "natural log of latency in seconds"},
)
```

This makes the origin and operation queryable without repeating them for every trial. The [provenance guide](provenance.md) explains harmonisation, source-author calculations and exceptional corrections.

## 6. Build and validate

Convert the common records into typed tables with `hard_data.table`. HaRD adds the remaining common relations as typed empty tables, alongside explicit coverage. For this teaching experiment, the omitted types of information were not collected.

```python
tables = {name: hard_data.table(name, rs) for name, rs in rows.items()}
coverage = {
    name: "present" if name in tables and len(tables[name]) else "not_collected"
    for name in hard_data.TABLES
    if name not in ("releases", "release_coverage")
}
tables = hard_data.release_tables(
    tables, release_id="demo-1", archive_name="Behaviour example",
    version="1", distribution="private",
    manifest_source_id=manifest_id, revision=revision, coverage=coverage,
)
root = hard_data.write_release(output, tables)
```

The full example then writes the specialist Parquet table using its explicit Arrow schema and records the original-file receipts in the native manifest. Its build function runs inside a shared ingestion boundary:

```python
specialist = pa.Table.from_pylist(native, schema=schema)
hard_data.write_parquet_batches(
    root / "native" / "behaviour_trials.parquet",
    specialist.to_batches(), schema,
)
hard_data.write_native_manifest(
    root, {"behaviour_trials": "native/behaviour_trials.parquet"},
    metadata={"source_receipts": receipts},
)
```

Use the local ingestion toolkit to keep original files separate from an atomic, validated output:

```python
from hard_data.ingestion import ingest_source, source_inventory, ingest_cli

def build(source_dir, work, target):
    # Read your originals from source_dir. Use work for temporary files.
    # Write all common and specialist archive files into the unused target path.
    ...
    
def ingest(dataset, source_dir, output):
    if dataset != "choice":
        raise ValueError("Unknown dataset")
    return ingest_source(source_dir, output, build)

ingest_cli(ingest, plan=lambda: "choice: example source layout")
```

The toolkit validates the complete common and native archive before the final rename. Your adapter still determines how to interpret the source files, derives scientific metadata, and records correct source and licence information. It can compare `source_inventory(source_dir)` before and after staging to detect changes in mutable originals. A multi-dataset builder may use `publish_archive(output, build, source_dirs=[...])` directly, with a callback receiving `work, target`.

Run `hard-data validate ./choice-archive` to check the common and specialist tables, cross-table references, manifests and declared local source receipts. Choose a new output path when rebuilding: releases preserve a fixed version of their data. For real datasets distinguish absent or unavailable information from information withheld from a particular distribution.

## 7. Ask a scientific question

The observations and study context are now queryable together. We can estimate the congruency cost while respecting the within-participant design. First calculate each person's mean correct-trial latency in each condition, then average the paired differences:

```sql
WITH by_person AS (
    SELECT o.participant_id, c.condition_label,
           avg(t.response_time_ms) AS mean_ms
    FROM behaviour_trials t
    JOIN observation_units o USING (observation_unit_id)
    JOIN conditions c ON t.condition_id = c.condition_id
    WHERE t.correct = 1
    GROUP BY o.participant_id, c.condition_label
), paired AS (
    SELECT participant_id,
           max(mean_ms) FILTER (WHERE condition_label = 'congruent') AS congruent,
           max(mean_ms) FILTER (WHERE condition_label = 'incongruent') AS incongruent
    FROM by_person GROUP BY participant_id
)
SELECT count(*) AS paired_people, avg(incongruent - congruent) AS mean_cost_ms
FROM paired
WHERE congruent IS NOT NULL AND incongruent IS NOT NULL;
```

The result is two paired people and a mean difference of 125 ms: 130 ms for participant 01 and 120 ms for participant 02.

You can run the same query from Python using the provided example:

```python
import hard_data
from pathlib import Path

with hard_data.connect("choice-archive") as db:
    print(db.execute(Path("examples/behaviour_congruency.sql").read_text()).fetchall())
```

The adapter also records this same within-person estimate as a statistical result linked to its sample, signed contrast and analysis derivation. Retrieve formatted values for a manuscript or report without rerunning the calculation:

```python
tables = hard_data.read_release("choice-archive")
values = hard_data.selected_values(tables, {
    "cost": {"alias": "congruency-cost", "fields": ["estimate", "n"], "decimals": 1}
})
print(values)
```

For a file that Quarto can read, use `hard_data.export_variables(tables, selection, output)` with the same selection. See [analysis and reporting](shared-analysis-results.md). To obtain the structured source citation, run `hard_data.citations(db, "demo-behaviour")` on an open archive connection. The tutorial citation is explicitly synthetic; for real sources use verified bibliographic records.

For a different research question, use the common catalogue in the same way:

```sql
SELECT dataset_id, name, unit, observation_grain
FROM measurements
ORDER BY dataset_id, name;
```

This query also works on archives of reading or respiratory physiology. Each retains different original observations, but uses the same representation for their scientific context.

## Adapt the example to your own data

Start by identifying the scientific unit of observation, the study design, the people or samples measured and the original definitions of the outcomes. Map these to the shared relations, then define specialist columns for the observations themselves. Preserve original units and identifiers; record conversions and calculations as explicit derivations.

For existing formats, use established readers. HaRD provides optional source readers for BIDS physiology and events, physiological EDF, WFDB, LabChart and EyeLink ASC, using mature format-specific libraries or the vendor converter. A domain adapter adds the scientific interpretation that a file reader cannot infer, including condition meanings, the sampling context and how measurements were obtained.

See the [adapter toolkit](adapter-toolkit.md) for reader examples, the [data dictionary](data-dictionary.md) for shared table definitions, and the [architecture overview](architecture.md) for how observations and evidence fit together.
