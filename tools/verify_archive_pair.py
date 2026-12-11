"""Acceptance checks across real archive bundles.

Run from an installed HaRD environment. See docs/archive-acceptance.md.
"""
from __future__ import annotations
import argparse
import json
import hashlib
import math
from pathlib import Path
import hard_data

# These queries are identical for every archive. They do not assume that
# an acquisition is a person, a source record is independent, or that a
# joined scalar outcome is a second observation.
QUERIES = {
    "datasets": """
        SELECT d.dataset_id, count(DISTINCT v.dataset_version_id) AS snapshots,
               count(DISTINCT p.participant_id) AS identified_participants
        FROM datasets d
        LEFT JOIN dataset_versions v USING(dataset_id)
        LEFT JOIN participants p USING(dataset_id)
        GROUP BY d.dataset_id ORDER BY d.dataset_id
    """,
    "source_records": """
        SELECT r.dataset_id, count(DISTINCT r.participant_record_id) AS source_records,
               count(DISTINCT r.participant_id) AS resolved_people,
               count(DISTINCT r.participant_record_id)
                   FILTER (WHERE r.participant_id IS NULL) AS unresolved_records,
               count(DISTINCT k.participant_record_key_id) AS native_keys
        FROM participant_records r
        LEFT JOIN participant_record_keys k USING(participant_record_id)
        GROUP BY r.dataset_id ORDER BY r.dataset_id
    """,
    "contexts": """
        SELECT dataset_id, unit_kind, count(*) AS n_contexts,
               count(*) FILTER (WHERE participant_id IS NULL) AS unidentified,
               count(*) FILTER (WHERE session_id IS NULL) AS unspecified_session
        FROM observation_units GROUP BY dataset_id, unit_kind
        ORDER BY dataset_id, unit_kind
    """,
    "measurement_scope": """
        SELECT measurement_kind, count(*) AS n_definitions
        FROM measurements GROUP BY measurement_kind ORDER BY measurement_kind
    """,
    "outcomes": """
        SELECT count(DISTINCT o.outcome_id) AS n_unique_outcomes,
               count(l.outcome_link_id) AS n_exposure_links,
               count(l.outcome_link_id) FILTER (WHERE l.assignment_id IS NULL) AS n_unresolved_assignments
        FROM outcomes o LEFT JOIN outcome_links l USING(outcome_id)
    """,
    "events": """
        SELECT count(*) AS timed_events, count(DISTINCT e.time_reference_id) AS clock_references,
               count(*) FILTER (WHERE e.duration IS NULL) AS unknown_duration
        FROM events e JOIN time_references t USING(time_reference_id)
    """,
    "coverage": """
        SELECT availability, count(*) AS relations
        FROM release_coverage WHERE dataset_id IS NULL AND scope IS NULL
        GROUP BY availability ORDER BY availability
    """,
}

def inspect_release(path):
    """Verify the immutable bundle and execute the same common queries."""
    tables=hard_data.read_release(path)
    if set(tables)!=set(hard_data.TABLES):
        raise AssertionError("missing common relations")
    for name in hard_data.TABLES:
        if not tables[name].schema.equals(hard_data.SCHEMAS[name],check_metadata=False):
            raise AssertionError(f"{name}: mismatched Arrow definition")
    native=hard_data.read_native_manifest(path,verify=True)
    with hard_data.connect(path, verify=False) as con:
        results={}
        for name,query in QUERIES.items():
            cursor=con.execute(query)
            fields=[d[0] for d in cursor.description]
            results[name]=[dict(zip(fields,row)) for row in cursor.fetchall()]
    return {
        "schema_version":hard_data.SCHEMA_VERSION,
        "hard_data_package_version":hard_data.__version__,
        "manifest_sha256":hashlib.sha256((Path(path)/"manifest.json").read_bytes()).hexdigest(),
        "native_manifest_sha256":hashlib.sha256((Path(path)/hard_data.NATIVE_MANIFEST).read_bytes()).hexdigest(),
        "native_table_counts":{name:entry["rows"] for name,entry in native["tables"].items()},
        "acceptance_script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "schema_fingerprint":hard_data.SCHEMA_FINGERPRINT,
        "release":tables["releases"].to_pylist()[0],
        "row_counts": {name:len(tables[name]) for name in hard_data.TABLES},
        "queries":results,
    }

def compare_scientific_metrics(metrics):
    """Compare actual pinned baseline and migration analysis outputs.

    Metrics are explicit name/unit/before/after/tolerance records. Exact counts
    use kind=count and integer values. Numeric tolerances must be declared.
    """
    names=set()
    output=[]
    for m in metrics:
        name=m["name"]
        if name in names: raise ValueError(f"Duplicate metric {name}")
        names.add(name)
        if not m.get("unit") or not m.get("source"):
            raise ValueError(f"{name}: unit and baseline source required")
        b,a=m["before"],m["after"]
        if m["kind"]=="count":
            if type(a) is not int or type(b) is not int:
                raise ValueError(f"{name}: counts must be integers")
            passed=a==b
        elif m["kind"]=="numeric":
            atol,rtol=m["atol"],m["rtol"]
            if any(not math.isfinite(x) for x in (a,b,atol,rtol)) or atol<0 or rtol<0:
                raise ValueError(f"{name}: invalid values/tolerances")
            passed=math.isclose(a,b,abs_tol=atol,rel_tol=rtol)
        else:
            raise ValueError(f"{name}: unknown metric kind")
        output.append({**m,"passed":passed})
    if not names: raise ValueError("Scientific metrics must not be empty")
    return output

def inspect_archive(bundle,metric_path):
    report=inspect_release(bundle)
    m=json.loads(Path(metric_path).read_text())
    if not m.get("baseline_revision") or not m.get("migration_revision"):
        raise ValueError("Pin baseline and migration revisions")
    if m.get("hard_data_schema_fingerprint") != hard_data.SCHEMA_FINGERPRINT:
        raise ValueError("Wrong HaRD dependency fingerprint")
    report["scientific_metrics"]=compare_scientific_metrics(m["metrics"])
    report["baseline_revision"]=m["baseline_revision"]
    report["migration_revision"]=m["migration_revision"]
    if not m.get("hard_data_source_revision"):
        raise ValueError("Pin HaRD source revision")
    report["hard_data_source_revision"]=m["hard_data_source_revision"]
    return report

def combine_reports(hera_report,harp_report):
    reports={"HERA":hera_report,"HARP":harp_report}
    for name,r in reports.items():
        if r["schema_fingerprint"]!=hard_data.SCHEMA_FINGERPRINT or r["schema_version"]!=hard_data.SCHEMA_VERSION:
            raise AssertionError(f"{name}: different canonical schema")
        if r["hard_data_package_version"]!=hard_data.__version__:
            raise AssertionError(f"{name}: different HaRD package version")
        if set(r["row_counts"])!=set(hard_data.TABLES) or set(r["queries"])!=set(QUERIES):
            raise AssertionError(f"{name}: incomplete common inspection")
        expected=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        if r["acceptance_script_sha256"]!=expected:
            raise AssertionError(f"{name}: different common acceptance script")
        r["scientific_metrics"]=compare_scientific_metrics(r["scientific_metrics"])
    hp=hera_report.get("hard_data_source_revision")
    rp=harp_report.get("hard_data_source_revision")
    if hp!=rp:
        raise AssertionError("Different HaRD source revision pins")
    passed=all(m["passed"] for r in reports.values() for m in r["scientific_metrics"])
    return {"passed":passed,"archives":reports}

def verify_pair(hera,harp,hera_metrics,harp_metrics):
    return combine_reports(inspect_archive(hera,hera_metrics),inspect_archive(harp,harp_metrics))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--hera");p.add_argument("--harp")
    p.add_argument("--hera-metrics");p.add_argument("--harp-metrics")
    p.add_argument("--inspect",help="Inspect a single real bundle in its own environment")
    p.add_argument("--metrics",help="Baseline/migration metrics for the single bundle")
    p.add_argument("--hera-report");p.add_argument("--harp-report")
    p.add_argument("--output",required=True)
    a=p.parse_args()
    if a.inspect and a.metrics:
        result=inspect_archive(a.inspect,a.metrics)
        passed=all(m["passed"] for m in result["scientific_metrics"])
    elif a.hera_report and a.harp_report:
        result=combine_reports(json.loads(Path(a.hera_report).read_text()),
                               json.loads(Path(a.harp_report).read_text()))
        passed=result["passed"]
    elif a.hera and a.harp and a.hera_metrics and a.harp_metrics:
        result=verify_pair(a.hera,a.harp,a.hera_metrics,a.harp_metrics)
        passed=result["passed"]
    else:
        p.error("Supply two bundles and metrics, one --inspect bundle and --metrics, or two aggregate reports.")
    Path(a.output).write_text(json.dumps(result,indent=2,default=str)+"\n")
    print(f"Phase 1 common acceptance: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1

if __name__=="__main__": raise SystemExit(main())
