# What was observed, and what was calculated?

A respiratory recording, an eye-tracking fixation and a published mean difference are all useful evidence. They are not the same type of evidence. HaRD preserves the original source and distinguishes what the original researchers measured, what they reported or calculated, and what an archive subsequently changed or calculated.

Consider a reading experiment. A source file contains a gaze duration in seconds, a stimulus identifier and a model-derived word frequency. The archive can express the gaze duration in milliseconds to make comparable observations easier to analyse, preserve the stimulus identifier, and retain the source frequency. If the archive calculates a new lexical-frequency estimate from a different corpus, that is a new measure, with its own definition and inputs. If the source contains an impossible gaze duration, an evidence-based correction can withhold it without losing the original value.

## Scientific observations and storage

| Value | Nature of the evidence | Where it belongs |
|---|---|---|
| Original gaze duration of 0.35 s | Source-recorded or source-processed, depending on the source's documented procedure | Original pinned file, then the canonical fixation or reading relation |
| Gaze duration of 350 ms | Harmonised units, same operational quantity | Canonical observation field, with the conversion documented |
| A published study's mean gaze duration | Source-reported result | Source evidence; the shared reported-result relations ([specification](summary-evidence-specification.md)) |
| Word frequency computed by the source authors | Source-derived | A source measure, with their method documented where available |
| Breath duration computed by the archive from waveform crossings | Archive-derived | Breath-level specialist table, linked to recording, detector and original samples |
| Invalid gaze duration withheld | Correction | Current observation value is null; an exact-row correction records the original value and evidence |

The storage principle is **one relation per scientific grain**. Stable fields describing one trial or one fixation may coexist in that relation. Waveform samples, breaths, trials and participant summaries have different grains and belong in separate relations linked by their actual identities. Alternative analytical definitions also deserve distinct measures when they answer different scientific questions. This preserves useful joins without creating many nearly identical copies of a large observation table.

Original assets are immutable when access rights permit retention. A canonical field can use standard units without storing an additional copy of every original scalar in Parquet: its pinned source and conversion rule make that change traceable. A genuine exceptional correction retains the original scalar and the evidence supporting the correction. Unknown source history remains unknown.

## Read the provenance of an existing archive

The common relations are already part of HaRD. A convenient DuckDB view, `field_provenance`, presents their field-level declarations in one place.

```python
import hard_data
with hard_data.connect("behaviour-release") as con:
    print(con.sql("""
      SELECT target_table, field_name, category, entity_key, source_id
      FROM field_provenance
      ORDER BY target_table, field_name, category
    """).df())
```

An origin claim describes the source. An archive activity describes something we did. Both can apply to the same field: a source-recorded quantity can be harmonised, and a source-derived variable can be further transformed. The view preserves both rather than assigning one ambiguous label. Input source IDs join to `sources`; field descriptions and units are in `field_definitions`, and operational measurement mappings in `measurement_sources`.

### Source origins

| Category | Meaning |
|---|---|
| `source_recorded` | A source observation, directly recorded according to its documented measurement procedure |
| `source_reported` | A quantity, result or attribute stated in source material |
| `source_derived` | The source researchers computed or processed this quantity |
| `source_unspecified` | The source field exists, but its measurement or processing history is unknown |
| `correction_evidence` | Evidence for an exceptional correction, including the source's original value |

### Archive activities

| Category | Meaning |
|---|---|
| `harmonised` | Re-expression of units, categories, identifiers or evidenced calibration, preserving operational meaning |
| `derived` | An archive calculation or estimate; this can be at the same observation grain or a different grain |
| `corrected` | An evidence-based change or withholding of an erroneous value |

No declaration means unknown provenance. It does not mean a field is originally recorded. A documented source field can have an unspecified origin; such information is useful without guessing its acquisition history.

## Declare provenance in an adapter

The [first adapter tutorial](writing-your-first-adapter.md) builds eight illustrative trial records. The same script stores original response time, source-coded accuracy and a log-transformed latency. It uses the ordinary canonical rows, and declares the transformations once.

```python
p = hard_data.ProvenanceBuilder(rows)  # rows is the usual dict of relation -> records

hard_data.declare_source_field(
    p, entity_table="behaviour_trials", field_name="response_time_ms",
    scope={"dataset_id": dataset_id}, source_id=source_id,
    where="behaviour_trials.tsv: response_time_ms column",
    origin="source_recorded",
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

This does not repeat the metadata across the trial rows. The scope is an equality selection on the actual target columns (here, `dataset_id`), and the declaration applies to every matching observation. Use narrower scopes when source files or processing differ. For example, a respiratory channel scope can use its recording and channel keys; a whole-relation declaration is `scope={}`. The compiled tables remain ordinary HaRD Parquet.

Define units and field meaning in the shared data dictionary, and register acquired or analysis measurement identities where they genuinely describe scientific quantities. [Measurement and provenance relationships](data-dictionary.md) describe exact field types and keys.

### Exceptional corrections

If a reading duration was 180 ms in the source but the documented correction withholds this impossible value, store null in the target observation and declare the specific correction. These are illustrative values and keys.

```python
key = {"reading_event_id": 17}
hard_data.declare_source_field(
    p, entity_table="reading_events", field_name="go_past_duration_ms",
    key=key, source_id=repair_evidence_source_id,
    where="duration repair ledger, row 17",
    origin="correction_evidence", original_value=180,
)
hard_data.declare_derivation(
    p, activity_type="corrected", entity_table="reading_events",
    fields="go_past_duration_ms", key=key,
    inputs=[{"source_id": repair_evidence_source_id, "locator": "row 17"}],
    software="reading adapter", software_version=adapter_revision,
    parameters={"reason": "go-past time shorter than gaze duration"},
)
```

The current corrected value lives in the actual observation, not a duplicate correction column. Query it with its exact row key and compare to the original recorded in `field_provenance.original_value`. Preserve source value zero and source null distinctly (explicit JSON null is valid). A correction has an exact target and accepted evidence; a systematic documented unit conversion is a harmonisation, not an error-correction ledger.

## Why these relations?

A source assertion and a computational derivation answer different scientific questions. HaRD uses the existing HED evidence format (source, location, quote and stated/inferred/assumed basis) for the former. Its native meanings are kept unchanged. The archive computation is represented separately by the existing `derivations`, `derivation_inputs` and `derived_fields`. The data dictionary uses BIDS variable-description concepts in `field_definitions` and the existing measurement mapping relation.

Field scopes are the small addition needed to avoid billions of identical provenance records. Scope selectors are JSON scalar equality predicates on real columns, not SQL strings or inferred identities. The validator resolves the fields and scopes against the actual tables, including registered specialist Parquet. Corrections retain exact keys and accepted source evidence. The machine-readable [provenance protocol](../src/hard_data/data/provenance-contract.json), executable [table contract](../src/hard_data/data/contract.json) and [data dictionary](data-dictionary.md) give researchers and agents the same meanings.
