"""Benchmark high-cardinality validation without native raw signals."""
import argparse,resource,time
import pyarrow as pa
import hard_data

def build(n):
    ids=[f"trial-{i}" for i in range(n)]
    data={
       "datasets":hard_data.table("datasets",[{"dataset_id":"d","name":"d"}]),
       "sources":hard_data.table("sources",[{"source_id":"src","source_type":"dataset","dataset_id":"d","revision":"v","access":"private"}]),
       "dataset_versions":hard_data.table("dataset_versions",[{"dataset_version_id":"v","dataset_id":"d","source_id":"src","version":"v"}]),
       "studies":hard_data.table("studies",[{"study_id":"s"}]),
       "conditions":hard_data.table("conditions",[{"condition_id":"c","study_id":"s","condition_label":"c","dataset_id":"d"}]),
       "measurements":hard_data.table("measurements",[{"measurement_id":"m","measurement_kind":"acquired","dataset_id":"d","name":"accuracy"}]),
    }
    def arrays(name, values):
        schema=hard_data.SCHEMAS[name]
        return pa.Table.from_arrays([
            pa.array(values[f.name],type=f.type) if f.name in values else pa.nulls(n,type=f.type)
            for f in schema],schema=schema)
    data["observation_units"]=arrays("observation_units",dict(observation_unit_id=ids,dataset_id=["d"]*n,dataset_version_id=["v"]*n,unit_kind=["trial"]*n,source_id=["src"]*n,native_record_key=[f'{{"trial":{i}}}' for i in range(n)]))
    data["outcomes"]=arrays("outcomes",dict(outcome_id=[f"o{i}" for i in range(n)],measurement_id=["m"]*n,observation_unit_id=ids,source_id=["src"]*n,native_record_key=[f'{{"outcome":{i}}}' for i in range(n)],value=[1.0]*n))
    data["assignments"]=arrays("assignments",dict(assignment_id=[f"a{i}" for i in range(n)],condition_id=["c"]*n,observation_unit_id=ids,assignment_status=["observed"]*n,source_id=["src"]*n))
    data["outcome_links"]=arrays("outcome_links",dict(outcome_link_id=[f"l{i}" for i in range(n)],outcome_id=[f"o{i}" for i in range(n)],observation_unit_id=ids,assignment_id=[f"a{i}" for i in range(n)],relation=["exposure"]*n,source_id=["src"]*n))
    return data

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--n",type=int,default=100000);a=p.parse_args()
    tables=build(a.n); start=time.perf_counter();hard_data.validate(tables)
    print(f"hard_data={hard_data.__version__} n={a.n} common_rows={4*a.n} elapsed={time.perf_counter()-start:.3f}s peak_rss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f}MiB")
