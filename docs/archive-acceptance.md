# Archive acceptance

The common schema is only useful if the same queries work on real HERA and HARP releases and the migration preserves scientific results.

## Run the shared checks

From a checkout with the pinned HaRD package installed:

```bash
python tools/verify_archive_pair.py \
  --hera /path/to/hera-bundle --harp /path/to/harp-bundle \
  --hera-metrics hera-baseline-comparison.json \
  --harp-metrics harp-baseline-comparison.json \
  --output acceptance.json
```

The script verifies the actual immutable Parquet release manifests and checksums, all canonical schemas, their common fingerprint, and the shared native specialist manifest with exact file hashes and canonical foreign-key checks. It executes identical DuckDB queries over datasets, source snapshots, identified participants vs unresolved source records, acquisition contexts, measurement definitions, uniquely identified scalar outcomes and exposure links, timed events and coverage. It deliberately does not pool different native clocks or count exposure links as independent outcomes.

The scientific comparison inputs must be produced by running the original pinned archive's actual analyses and running the same analyses on the rebuilt archive. They have this shape:

```json
{
  "baseline_revision": "pinned original archive revision",
  "migration_revision": "pinned migrated archive revision",
  "hard_data_schema_fingerprint": "the exact HaRD schema fingerprint",
  "hard_data_source_revision": "exact pinned HaRD Git commit",
  "metrics": [
    {"name": "eligible observations", "kind": "count", "unit": "rows",
     "source": "pinned analysis script and selection", "before": 100, "after": 100},
    {"name": "mean measurement", "kind": "numeric", "unit": "ms",
     "source": "pinned analysis script and selection", "before": 200.0,
     "after": 200.0, "atol": 0.000001, "rtol": 0.0}
  ]
}
```

The numbers above illustrate the format, not empirical results. Counts are exact integers. Numerical tolerances must be explicitly chosen to match preserved units and numerical precision; any scientific correction to an earlier error should be reported separately, not concealed in a tolerance. Metrics must include scientifically meaningful quantities, denominators, identity counts, outcomes and clock/timing validation, not just a few row counts. HERA and HARP domain adapters validate their native observation tables independently; this shared harness validates the common release contract and compares the actual domain-analysis outputs. No raw data are copied into the acceptance report.

The unit tests use small conformance fixtures. Passing the unit tests is not evidence that real HERA and HARP archive migrations have passed.

## Archives on different computers

Run the same inspector on each authorised machine without copying participant or raw-data files:

```bash
python tools/verify_archive_pair.py --inspect /path/to/hera \
    --metrics hera-baseline-comparison.json --output hera-inspection.json
python tools/verify_archive_pair.py --inspect /path/to/harp \
    --metrics harp-baseline-comparison.json --output harp-inspection.json
```

Transfer only the resulting aggregate scientific reports and combine them:

```bash
python tools/verify_archive_pair.py --hera-report hera-inspection.json \
    --harp-report harp-inspection.json --output acceptance.json
```

Each local inspection verifies the bundle independently. The combined report requires the same HaRD package version, physical schema fingerprint, HaRD source revision and inspector script digest in both reports; it retains the manifest digest and aggregate common-query results. It does not replace the original local source validation.
