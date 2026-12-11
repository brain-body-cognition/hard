"""Generate a standalone evidence archive from a small paired experiment."""
from pathlib import Path
import sys
import json
import numpy as np
from scipy.stats import ttest_rel
import hard_data

def make_context(w, key, *, title, design, measurement, unit, n, source, revision,
                 locator, code_revision=None, source_hash=None):
    study=key+":study"; exp=key+":experiment"; sample=key+":sample"; measure=key+":measurement"
    src=key+":source"; code=key+":script"; d=key+":analysis"; manifest=key+":manifest"
    w.add("studies",study_id=study,title=title)
    w.add("experiments",experiment_id=exp,study_id=study,experiment_label="1",design=design)
    w.add("samples",sample_id=sample,study_id=study,experiment_id=exp,
          n_analysed=n,unit_of_analysis="participant")
    w.add("measurements",measurement_id=measure,measurement_kind="analysis_definition",
          study_id=study,experiment_id=exp,name=measurement,unit=unit)
    w.add("sources",source_id=src,source_type="analysis_output",access="private",
          url=source,revision=revision,sha256=source_hash)
    w.add("sources",source_id=manifest,source_type="manifest",access="private",revision=revision)
    w.add("study_sources",study_id=study,source_id=src,relation="IsDerivedFrom")
    if code_revision:
        w.add("sources",source_id=code,source_type="code",access="private",
              local_ref="examples/shared_results.py",revision=code_revision)
        w.add("derivations",derivation_id=d,activity_type="derived",code_source_id=code,
              software="Python scipy",software_version=__import__("scipy").__version__,
              parameters=hard_data.canonical_json({"analysis":locator}))
        w.add("derivation_inputs",input_id=d+":input",derivation_id=d,source_id=src,locator=locator)
    return dict(study=study,experiment=exp,sample=sample,measurement=measure,source=src,
                derivation=d if code_revision else None,manifest=manifest)

def contrast(w,c,key,name,orientation):
    return w.add("contrasts",contrast_id=key,study_id=c["study"],experiment_id=c["experiment"],
          measurement_id=c["measurement"],contrast_name=name,orientation=orientation,
          contrast_type="contrast")["contrast_id"]

def paired_example(w):
    path=Path(__file__).with_name("data")/"paired_demo.csv"
    data=np.loadtxt(path,delimiter=",",skiprows=1)
    a,b=data[:,1],data[:,2]; test=ttest_rel(b,a); ci=test.confidence_interval()
    n=len(a)
    c=make_context(w,"paired",title="Illustrative paired experiment",design="within-participant",
          measurement="score",unit="point",n=n,source="examples/data/paired_demo.csv",
          revision=hard_data.file_sha256(path),locator="All rows, B minus A",code_revision=hard_data.file_sha256(__file__),
          source_hash=hard_data.file_sha256(path))
    cid=contrast(w,c,"paired:contrast","B minus A","positive = B greater than A")
    for i,(label,values) in enumerate([("A",a),("B",b)]):
        cond="paired:"+label
        w.add("conditions",condition_id=cond,study_id=c["study"],experiment_id=c["experiment"],
              condition_label=label)
        w.add("contrast_terms",contrast_id=cid,term_order=i,term_label=label,
              coefficient=(-1 if i==0 else 1),condition_id=cond)
    summary=w.save_cells(alias="condition summaries",measurement_id=c["measurement"],sample_id=c["sample"],
        derivation_id=c["derivation"],cells=[
        dict(condition_id="paired:"+label,cell_label=label,n=n,mean=float(values.mean()),
             sd=float(values.std(ddof=1)),unit="point",count_unit="participant")
        for label,values in [("A",a),("B",b)]],covariances=[
        dict(condition_id_a="paired:A",condition_id_b="paired:B",covariance_type="participant_cell",
             statistic_type="covariance",value=float(np.cov(a,b,ddof=1)[0,1]),n_pair=n,
             count_unit="participant",unit="point_squared")])
    rid=w.result(alias="paired-ttest",measurement_id=c["measurement"],sample_id=c["sample"],
          contrast_id=cid,derivation_id=c["derivation"],test_method="paired_t",
          observed_direction=1,estimation_parameter="mean_difference",estimate_scale="linear",
          statistics=[hard_data.statistic("estimate",(b-a).mean(),unit="point"),
                      hard_data.statistic("se",(b-a).std(ddof=1)/np.sqrt(n),unit="point"),
                      hard_data.statistic("t",test.statistic,df_den=test.df,sidedness="two-sided"),
                      hard_data.statistic("p",test.pvalue,sidedness="two-sided"),
                      hard_data.statistic("confidence_interval",lower=ci.low,upper=ci.high,
                        interval_level=.95,interval_type="confidence",unit="point"),
                      hard_data.statistic("n",n,count_unit="participant")])
    w.add("result_links",from_result_id=rid,to_result_id=summary,relation="uses_moments")
    return c,rid

def build(root):
    root=Path(root); root.mkdir()
    w=hard_data.ResultWriter()
    c,rid=paired_example(w)
    release=w.release(root/"archive",release_id="shared-results-example",archive_name="Shared results example",
                      revision="1",manifest_source_id=c["manifest"])
    tables=hard_data.read_release(release)
    selection={
      "paired":dict(result_id=rid,fields=["estimate","se","t","p","df","n","ci"],decimals=2)}
    hard_data.export_variables(tables,selection,root/"_variables.yml")
    (root/"selection.json").write_text(json.dumps(selection,indent=2,sort_keys=True)+"\n")
    return tables

if __name__=="__main__":
    build(sys.argv[1])

