# Querying and downloading hosted research data

HaRD can query a hosted archive directly or download a verified local copy. A hosted dataset contains the same `manifest.json`, canonical Parquet tables and, when present, `native-manifest.json` and specialist Parquet tables as a local archive.

Install the optional hosted-access tools:

```sh
python -m pip install 'harmonised-research-data[remote]'
```

## Run SQL without downloading the archive

```python
import hard_data

repo = "your-lab/your-archive"
revision = "v1"  # any exact commit ID, tag or branch
with hard_data.connect_remote(repo, revision) as db:
    print(db.execute("SELECT dataset_id, name FROM datasets ORDER BY dataset_id").fetchall())
    print(db.execute("SELECT getvariable('hard_remote_revision')").fetchone())
    print(hard_data.cite(db, "your-dataset-id", format="url"))
```

HaRD resolves the requested revision once to a commit and uses that exact commit for every file. Record the resolved revision in your analysis. Canonical and specialist relations use the same table names as a local archive, so ordinary DuckDB SQL and the citation API work with either.

DuckDB uses HTTP range requests to read the needed parts of Parquet files. This checks manifest structure and linkage but does **not** hash all data or verify all scientific constraints. The connection variable `hard_verification` is `manifest_structure_only`. To verify data bytes and constraints, download a local release.

## Download a verified catalogue

```python
result = hard_data.download_release(repo, revision, "local-archive")
print(result.revision, result.verified_files)
with hard_data.connect(result.path) as db:
    print(db.execute("SELECT count(*) FROM datasets").fetchone())
```

This reads the complete canonical and native catalogue, verifies declared file hashes and source/asset receipts, and runs the usual local HaRD schema and relationship checks. The destination must not already exist. A failed verification does not leave a finished archive at that destination. Pass `expected_archive_name` and/or `expected_distribution` to reject a different edition before downloading its files.

Both functions detect an archive at the dataset repository root or in `data/`. Use `root=""`, `root="data"` or another relative directory to choose explicitly. Public requests do not use saved login credentials; use `token=True` to opt into your cached Hugging Face token for a private repository, or pass a token explicitly.

The same operations are available at the command line:

```sh
hard-data remote-sql your-lab/your-archive v1 "SELECT * FROM datasets"
hard-data download your-lab/your-archive v1 local-archive
```

## Select separable assets for particular datasets

Some archives retain large original data files separately from their common tables. For example, an archive can store continuous recordings separately from the catalogue that describes them. An adapter can select these files without pretending that the entire catalogue has been scientifically subsetted:

```python
def select_assets(db, dataset_ids, metadata):
    # Example: this archive's native metadata indexes its optional files by
    # canonical dataset ID. Each receipt has a relative path and SHA-256.
    if dataset_ids is None:
        dataset_ids = tuple(row[0] for row in db.execute("SELECT dataset_id FROM datasets").fetchall())
    return [metadata["files_by_dataset"][dataset] for dataset in dataset_ids]

result = hard_data.download_release(
    repo, revision, "selected-recordings",
    datasets=["your-dataset-id"], select_assets=select_assets,
)
```

The selector receives the verified local DuckDB catalogue, resolved canonical dataset IDs (or `None` for all), and native manifest metadata. Selectors may query specialist relation paths as well as metadata. File receipts use `path`, `sha256` and optional `bytes`; an explicit selector can also supply an external HTTPS `url` for a source-pinned file. Returned bytes must match the receipt; account tokens are not forwarded to external URLs.

Dataset IDs and exact unambiguous archive/source aliases follow the same selection rules as citations. The complete canonical and native catalogue and required receipts are always retained. Selection only reduces separately downloadable optional files. Monolithic Parquet tables are not physically split, and the local release remains a catalogue of the complete archive. Without an adapter selector, no optional files are added; `result.selected_assets` identifies the optional assets that were requested, and `result.verified_files` counts the verified files, excluding the revision-pinned manifests themselves.
