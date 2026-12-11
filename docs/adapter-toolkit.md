# Building research archives with HaRD

A research archive should make it cheap to bring a new dataset into a cumulative scientific resource. A researcher needs to preserve the observations and their scientific context, not write a new database, identity scheme, provenance format and file reader for every project. HaRD provides the common infrastructure so specialists can concentrate on what a dataset actually measures.

The intended resource spans experimental psychology and related disciplines: hundreds of raw reusable datasets, recordings and trial tables, linked to source publications, protocols, participants, experimental designs and operational measurement definitions. The later reported-summary layer will make evidence from publications with no accessible raw observations part of the same queryable resource. Meta-analysis, including GenMA, is one consumer rather than the architecture's defining purpose.

## A third archive: behavioural experiments

For a step-by-step introduction, see [Writing your first adapter](writing-your-first-adapter.md).

Run the [behavioural example](../examples/behavioural_archive.py) with the included eight synthetic trial rows and protocol:

```bash
python examples/behavioural_archive.py --dataset choice --source-dir examples/data --output choice-archive
```

It reads the original TSV, registers its checksum and protocol, identifies the study and participant source keys, records the documented within-participant congruency design, and emits a specialist table of stimuli, response times and accuracy. It writes the shared manifest and native tables using HaRD. The example's values are invented solely to illustrate the workflow.

```python
import hard_data

with hard_data.connect("choice-archive") as db:
    print(db.execute("""
      SELECT condition_label, count(*) AS trials, avg(response_time_ms) AS mean_ms
      FROM behaviour_trials JOIN conditions USING(condition_id)
      GROUP BY condition_label ORDER BY condition_label
    """).fetchall())
```

The domain-specific question uses the specialist observation table. The same catalogue query can run unchanged on a reading, respiration or choice archive:

```sql
SELECT dataset_id, measurement_kind, name, unit
FROM measurements
ORDER BY dataset_id, name;
```

An existing lab does not need to implement forty table writers. Build the known relationships with `hard_data.table`, use `hard_data.align_table` for typed Arrow projections, and leave unavailable common relations as explicitly typed empty tables with truthful coverage. New measurement types belong in specialist tables; they link to common IDs without creating a parallel study or participant dialect.

## Reusable adapter primitives

- `hard_data.SourceRegistry`: register exact source artifacts, URLs/local references, revision, checksum, access and licence. It detects conflicting registrations; `add(row)` preserves exact known source fields, including both URL and local reference when verified. Dataset and participant identities are separate; matching native strings do not establish shared people.
- `hard_data.stable_id`, `hard_data.canonical_json`: deterministic IDs and explicit source keys. Supply the actual dataset/version/namespace, rather than hashing a name alone. The separator argument allows an established opaque identifier format to retain its bytes.
- `hard_data.file_receipt`, `hard_data.verify_file_receipts`: validate local source bytes against a pinned inventory. Acquisition credentials, rights decisions and repository-specific download policy remain the caller's responsibility.
- `hard_data.align_table`: project Arrow rows into the authoritative common physical schema. Missing nullable fields become typed nulls; required fields and type mismatches are errors. An adapter may explicitly request Arrow safe casts, but scientific unit conversions remain explicit.
- `hard_data.write_parquet_batches`: bounded native batch writer, exact declared Arrow schema, checksummed immutable output. Domain metadata and scientific interpretation remain in the adapter.
- `hard_data.write_release`, `hard_data.write_native_manifest`, `hard_data.connect`: one versioned catalogue, native integrity manifest and DuckDB query interface. Use `hard-data validate <archive>` to verify the complete common and native bundle. When the native manifest declares local original-source receipts under `metadata.source_receipts`, their actual bytes are verified too. Use `metadata.asset_receipts` for locally stored associated native assets (e.g. waveform files, stimuli and supporting provenance artifacts), which are checked the same way; remote source references and access-controlled originals remain explicit provenance, not an assertion that validation downloaded them.

## Reading raw source formats

BIDS, EDF and EyeLink are not interchangeable byte formats. Keep the original artifact and receipt, preserve units, timing grid and software version, and record any extraction or calibration as a derivation. Avoid assigning a common clock or resampling just to put channels in one table.

### BIDS tabular physiology and events

```python
from hard_data.readers.bids import read_physio, inherited_sidecar, matching_events, read_events

metadata, sidecar_files = inherited_sidecar(dataset_root, physio_path)
samples, source_metadata = read_physio(physio_path, root=dataset_root)
events_path = matching_events(dataset_root, physio_path)
events = read_events(events_path) if events_path else None
```

The reader follows native `Columns`, `SamplingFrequency`, and `StartTime`; it retains missing values, inherited sidecars, extra event columns and negative onsets. It does not infer metadata for nonstandard derivatives, align clocks or generate synthetic events. Record the contributing sidecars as sources. Use the upstream [BIDS specification and validator](https://bids-specification.readthedocs.io/en/v1.11.2/) for a full BIDS dataset claim.

### Physiological EDF and EDF+

Install the optional `edf` extra; [edfio](https://edfio.readthedocs.io/en/stable/) reads the recording and retains annotation, signal metadata, native digital samples and physical calibration.

```python
from hard_data.readers.physiology import read_edf, edf_grids
recording = read_edf("record.edf")
grids = edf_grids("record.edf")  # separate native sample rates, gain, offset, unit
```

Where annotations, time discontinuities or the recording start matter, inspect the original edfio object rather than infer a single grid. Duplicate same-rate source labels require explicit disambiguation.

### WFDB

Install the optional `wfdb` extra. [WFDB](https://wfdb.readthedocs.io/) is the specialist reader; HaRD preserves its original units and native frame layout.

```python
from hard_data.readers.physiology import read_wfdb
record = read_wfdb("bidmc01", physical=False)
```

Digital counts, native sampling metadata and calibration can be retained without silently averaging frames. The wrapper uses the established rdrecord API used by existing HARP adapters; its upstream migration to the new WFDB API is an implementation concern, not a change in archive semantics.

### LabChart ADInstruments (.adicht)

Install the optional `labchart` extra for [adichtion](https://github.com/emilwalsted/adichtion). `hard_data.readers.labchart.read_adicht` opens the original source via that library. HARP's existing tested Event-Manager comment compatibility patch is reused for supported adichtion versions 1.1.0 and 1.2.0. It preserves the original record and comment clocks; channel scaling, source-specific respiratory sensor selection and downstream extraction are domain responsibilities.

### EyeLink EDF and ASC

EyeLink's binary EDF is not physiological EDF. Use the installed SR Research EDF2ASC converter or a library that works with SR Research's EDF API (e.g. [eyelinkio](https://github.com/scott-huberty/eyelinkio)); its wrapper is open source but relies on vendor binaries. HaRD does not ship or recreate those binaries. MNE's [EyeLink reader](https://mne.tools/stable/auto_tutorials/io/70_reading_eyetracking_data.html) accepts ASC when a continuous-analysis representation is wanted.

```python
from hard_data.readers.eyelink import convert_edf, read_asc

receipt = convert_edf("record.edf", "record.asc", executable="/path/to/edf2asc")
with open("record.asc","rb") as source:
    samples, events, messages, trials, metadata = read_asc(source)
```

The converter receipt records source/output hashes, exact flags, output mode and log. Pass `output_directory=True` for HERA's verified vendor `-p` output-directory invocation. The source-preserving ASC reader is reused from HERA's existing native-samples extraction: it retains native timestamps and resets, file-local trial and recording block identities, eye declarations, gaze/pupil values, fixation/saccade/blink events, raw messages and malformed source rows. It does not claim a shared time origin. A dataset-specific adapter interprets trigger messages and experimental conditions. The ASC reader works one recording at a time; large archives should stage records incrementally.

## Extracting scientific metadata

Read source protocols and papers before interpreting assignments, measures and sample identities. Store original source locations and exact HED evidence objects, then add structured, typed records only when their meanings are known. Existing source-reader libraries are the default for MAT, R, Excel, HDF5, TSV, BIDS and device formats; HaRD does not reimplement their parsers. Domain adapters decide how columns, clocks, units and experimental contrasts correspond to scientific concepts.

The installed summary-evidence layer represents structured original statistics and uncertainty from articles, with source locators and derivation records. No raw-data file, measurement or participant rows should be invented when a paper alone is available.

## Source-format verification

The reader suite was exercised on the original public BIDMC record `bidmc01`: 60,001 samples in five channels at 125 Hz. The digital samples and original WFDB calibration reproduced the physical values exactly in all five channels. The pinned source data/header SHA256 values are `b1666c7f2f117be6dc04cae2e7016b3315775edb9ad7c7ee53fa9c110937560b` and `f43b0b139ad8f4d45097403b7179e1e6f8bda17dfd06dba504faf39a115aa27f` (PhysioNet [BIDMC](https://physionet.org/content/bidmc/1.0.0/)).

A real OpenNeuro [ds004926](https://doi.org/10.18112/openneuro.ds004926.v1.3.1) BIDS events file retained 20 events, all extra source columns and native onsets spanning 20.020–268.759 s (source SHA256 `7a0b820498ce4b7c7924c0ad0d16e13a61ba8728d9e5b310cdf7f9affed9c488`). Its nonstandard derivative physiology data use a source header and a unit-bearing sampling-frequency string; their scientific interpretation belongs to the specific adapter, not a guessed BIDS conversion.

EDF/EDF+ multirate digital calibration, BIDS physiology sidecar inheritance, LabChart v27 comments and EyeLink ASC/external-converter invocation are tested with targeted generated fixtures. No confidential real LabChart or EyeLink binary recordings are included. The exact native reader source and optional library versions are explicit so these can be exercised on authorised original files.

## Cite source works

Use the shared citation functions to retrieve the exact dataset or publication references associated with an archive.

```python
import hard_data

with hard_data.connect("research-archive") as connection:
    references = hard_data.citations(connection, "dataset-id")  # standard CSL JSON objects
    print(hard_data.cite(connection, "dataset-id", format="apa"))
    print(hard_data.cite(connection, dataset_id=["first", "second"], format="bibtex"))
    print(hard_data.cite(connection, study_id="study-id", format="csljson"))
```

Dataset selectors accept canonical dataset IDs and exact unambiguous archive aliases. Study selectors use canonical study IDs; selecting a study retrieves only explicitly linked works. Multiple selectors deduplicate bibliographic works, including shared repository or platform references. No selectors retrieves all connected datasets. Missing citations or ambiguous aliases raise an error rather than guess a reference.

Adapters retain the verified bibliographic record from the original source as standard CSL JSON in `publications.citation`. Its `id` must equal the canonical `publication_id`; preserve author, title, DOI, year, dataset version and other verified fields. Link bibliographic sources through `sources.publication_id`, with explicit `References` links from the dataset-version source, and `study_sources` for individual studies. Dataset links do not propagate across all studies in a shared dataset.

The common format, `citations()` and `format="csljson"` need no external renderer. APA Markdown and BibLaTeX-compatible BibTeX (which retains dataset version and DOI) use locally installed [Pandoc](https://pandoc.org/installing.html) and the bundled APA 7 CSL style. No citation metadata is looked up on the internet at query time.

## Export to CSV

Use the CLI to export a standalone Parquet file, a table from a validated local HaRD bundle, or the result of a single SQL SELECT:

```sh
hard-data export observations.parquet --output observations.csv
hard-data export choice-archive --table behaviour_trials --output trials.csv
hard-data export choice-archive --sql 'SELECT response_time_ms FROM behaviour_trials' --output times.csv
```

Choose exactly one of `--table` and `--sql` for a bundle; omit both for a standalone file. Exports use DuckDB directly, include a header row, and refuse to overwrite an existing output. CSV is a convenience interchange format: missing values and empty strings can be ambiguous, and Arrow/Parquet types, units and provenance are not retained in the CSV. Keep the source bundle for reproducible work.
