from pathlib import Path
import importlib.util
import json
import hard_data
import pytest

def demo():
    path=Path(__file__).parents[1]/"examples"/"shared_results.py"
    spec=importlib.util.spec_from_file_location("shared_results",path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod

def test_archive_and_export(tmp_path):
    mod=demo()
    a=mod.build(tmp_path/"one")
    b=mod.build(tmp_path/"two")
    first=tmp_path/"one"/"_variables.yml"
    assert first.read_bytes()==(tmp_path/"two"/"_variables.yml").read_bytes()
    v=json.loads(first.read_text())
    assert v["paired"]["estimate"]=="2.33"
    con=hard_data.connect(tmp_path/"one"/"archive")
    assert con.execute("select count(*) from results").fetchone()[0]==2
    assert len(hard_data.wide_results(a))==2
    assert con.execute("SELECT count(*) FROM condition_moments").fetchone()[0]==2
    assert con.execute("SELECT n_pair FROM condition_covariances").fetchone()[0]==6
    assert con.execute("SELECT count(*) FROM result_links WHERE relation='uses_moments'").fetchone()[0]==1
    assert (tmp_path/"one"/"_variables.yml.receipt.json").exists()
    assert hard_data.selected_values(a,{"diff":{"alias":"paired-ttest","statistic_type":"estimate","decimals":2}})=={"diff":"2.33"}
    with pytest.raises(ValueError): hard_data.selected_values(a,{"bad":{"alias":"nonexistent","statistic_type":"t"}})
    with pytest.raises(ValueError): hard_data.selected_values(a,{"missing":{"result_id":"x","statistic_type":"t"}})


def test_broom_mapping_is_explicit():
    # Example shape from broom::tidy(htest); actual R script is provided separately.
    row={"estimate":2.3333333333,"statistic":5.533985905,"parameter":5,
         "p.value":.00265,"conf.low":1.2,"conf.high":3.4,"method":"Paired t-test","alternative":"two.sided","conf.level":.95,"null.value":0,"n_pairs":6}
    s=hard_data.broom_ttest(row)
    assert [q["statistic_type"] for q in s]==["estimate","t","p","confidence_interval","n"]
    assert s[1]["df_den"]==5
    assert s[1]["sidedness"]=="two-sided"
    assert s[-1]["value"]==6
    with pytest.raises(ValueError,match="count conflicts"): hard_data.broom_ttest({**row,"n_pairs":7})
    with pytest.raises(ValueError): hard_data.broom_ttest({**row,"method":"Wilcoxon signed rank test"})


def test_identity_and_censoring():
    w=hard_data.ResultWriter()
    w.add("sources",source_id="paper",revision="r1")
    context=dict(measurement_id="x",sample_id="s",source_id="paper",source_locator="table 1",
                 statistics=[hard_data.statistic("p",.00002,operator="lt")])
    rid=w.result(alias="contrast",**context)
    with pytest.raises(ValueError,match="collision"):
        w.result(alias="new display name",**context)
    w.add("sources",source_id="reanalysis",revision="r2")
    other=w.result(alias="contrast",**dict(context,source_id="reanalysis"))
    assert other!=rid
    t=w.tables()
    with pytest.raises(ValueError,match="exactly one"):
        hard_data.selected_values(t,{"p":{"alias":"contrast","statistic_type":"p"}})
    assert hard_data.selected_values(t,{"p":{"result_id":rid,"statistic_type":"p","decimals":3}})=={"p":"< 2e-05"}
    with pytest.raises(ValueError): hard_data.statistic("credible_interval",lower=float("nan"),upper=3,interval_level=.95)
    with pytest.raises(ValueError): hard_data.statistic("confidence_interval",lower=0,upper=float("inf"),interval_level=.95)
    assert hard_data.statistic("confidence_interval",lower=0,upper=float("inf"),interval_level=.95,sidedness="greater")

def test_package_version():
    assert hard_data.__version__=="0.3.0"
    assert hard_data.SCHEMA_VERSION=="0.3.0"
    assert "run_id" in hard_data.SCHEMAS["results"].names
    assert "interval_method" in hard_data.SCHEMAS["result_statistics"].names

def test_public_example_default_and_receipt(tmp_path):
    a=demo().build(tmp_path/"paired")
    assert len(a["results"])==2
    path=tmp_path/"paired"/"_variables.yml"
    receipt=json.loads(Path(str(path)+".receipt.json").read_text())
    assert receipt["output_sha256"]==hard_data.file_sha256(path)
    assert receipt["package_version"]==hard_data.__version__
    assert all(len(row["statistic_sha256"])==64 for row in receipt["selected"].values())
    with pytest.raises(ValueError,match="incorrect unit"):
        hard_data.selected_values(a,{"x":{"alias":"paired-ttest","fields":["or"]}})
    with pytest.raises(ValueError,match="duplicate output"):
        hard_data.selected_values(a,{"x":{"alias":"paired-ttest","fields":["estimate"]},
                               "x.estimate":{"alias":"paired-ttest","statistic_type":"estimate"}})
    # Same ID but altered value is detectably different in the receipt.
    stats=a["result_statistics"].to_pylist()
    q=next(r for r in stats if r["statistic_type"]=="estimate")
    q["value"]+=1
    b=dict(a,result_statistics=hard_data.table("result_statistics",stats))
    out=tmp_path/"altered.yml"
    hard_data.export_variables(b,{"x":{"alias":"paired-ttest","statistic_type":"estimate"}},out)
    changed=json.loads(Path(str(out)+".receipt.json").read_text())
    assert changed["selected"]["x"]["statistic_id"]==receipt["selected"]["paired.estimate"]["statistic_id"]
    assert changed["selected"]["x"]["statistic_sha256"]!=receipt["selected"]["paired.estimate"]["statistic_sha256"]

def test_covariance_and_result_scope_validation(tmp_path):
    a=demo().build(tmp_path/"paired")
    results=a["results"].to_pylist()
    effect=next(r for r in results if r["result_type"]=="effect")
    summary=next(r for r in results if r["result_type"]=="condition_summary")
    def changed(name,row):
        return dict(a,**{name:hard_data.table(name,a[name].to_pylist()+[row])})
    for relation,target in [("unsupported",summary["result_id"]),("uses_moments",effect["result_id"])]:
        with pytest.raises(hard_data.ValidationError,match="result_links"):
            hard_data.validate(changed("result_links",dict(from_result_id=effect["result_id"],to_result_id=target,relation=relation)))
    est=next(r["statistic_id"] for r in a["result_statistics"].to_pylist() if r["statistic_type"]=="estimate")
    for kind,value in [("covariance",float("nan")),("correlation",2.),("covariance",-1.)]:
        with pytest.raises(hard_data.ValidationError,match="result_covariances"):
            hard_data.validate(changed("result_covariances",dict(result_covariance_id="bad",statistic_id_a=est,
                   statistic_id_b=est,statistic_type=kind,value=value)))
    cov=a["condition_covariances"].to_pylist()
    for key,value in [("covariance_type","unknown"),("statistic_type","unknown"),("count_unit","trial"),("n_pair",7)]:
        bad=dict(cov[0],**{key:value})
        with pytest.raises(hard_data.ValidationError,match="condition_covariances"):
            hard_data.validate(dict(a,condition_covariances=hard_data.table("condition_covariances",[bad])))
    sample=dict(a["samples"].to_pylist()[0],sample_id="unrelated",parent_sample_id=None)
    cells=a["condition_moments"].to_pylist()
    cells[0]["sample_id"]="unrelated"
    b=dict(changed("samples",sample),condition_moments=hard_data.table("condition_moments",cells))
    with pytest.raises(hard_data.ValidationError,match="outside joint summary"):
        hard_data.validate(b)
    sample["parent_sample_id"]=summary["sample_id"]
    b=dict(a,samples=hard_data.table("samples",a["samples"].to_pylist()+[sample]),
           condition_moments=hard_data.table("condition_moments",cells))
    hard_data.validate(b)
    with pytest.raises(hard_data.ValidationError,match="disjoint samples"):
        hard_data.validate(dict(b,sample_links=hard_data.table("sample_links",[
            dict(from_sample_id=sample["sample_id"],to_sample_id=summary["sample_id"],relation="disjoint",overlap_n=1)])))

def test_statistical_domains_and_censored_labels():
    for kind in ("f","chi_square","bayes_factor","effective_n"):
        with pytest.raises(ValueError): hard_data.statistic(kind,-1)
    with pytest.raises(ValueError): hard_data.statistic("estimate")
    assert hard_data.statistic("p",original_report="significant; no threshold given")["value"] is None
    w=hard_data.ResultWriter()
    w.add("sources",source_id="paper",revision="r1")
    rid=w.result(alias="or",measurement_id="m",sample_id="s",source_id="paper",source_locator="table 1",
        statistics=[hard_data.statistic("estimate",1.1,unit="odds_ratio",operator="lt"),
                    hard_data.statistic("credible_interval",lower=.9,upper=1.3,interval_level=.95,unit="odds_ratio")])
    with pytest.raises(ValueError,match="exact estimate"):
        hard_data.selected_values(w.tables(),{"x":{"result_id":rid,"fields":["or_cri_str"]}})
    assert hard_data.selected_values(w.tables(),{"x":{"result_id":rid,"fields":["or"]}})["x"]["or"]=="< 1.1"

def test_result_identity_canonicalizes_optional_fields():
    def create(explicit):
        w=hard_data.ResultWriter()
        w.add("sources",source_id="code",revision="r")
        d=dict(derivation_id="d",activity_type="derived",code_source_id="code")
        if explicit: d.update(software=None,executed_at=None)
        w.add("derivations",**d)
        i=dict(input_id="i",derivation_id="d",source_id="code")
        if explicit: i.update(entity_table=None,selection=None)
        w.add("derivation_inputs",**i)
        return w.result(alias="a",measurement_id="m",sample_id="s",derivation_id="d",
                        statistics=[hard_data.statistic("estimate",1.)])
    assert create(False)==create(True)

def test_synthetic_composite_interval():
    w=hard_data.ResultWriter(); w.add("sources",source_id="synthetic",revision="r1")
    ids=[]
    for unit,est,lo,hi in [("odds_ratio",1.20,.85,1.55),("percentage_point",3.4,-1.2,7.9)]:
        ids.append(w.result(alias=unit,measurement_id="m",sample_id="s",source_id="synthetic",
                     source_locator=unit,statistics=[hard_data.statistic("estimate",est,unit=unit),
                     hard_data.statistic("credible_interval",lower=lo,upper=hi,interval_level=.95,unit=unit)]))
    v=hard_data.selected_values(w.tables(),{"test.or":{"result_id":ids[0],"fields":["or","lo","hi","or_cri_str"],"decimals":2},
                                      "test.pp":{"result_id":ids[1],"fields":["est","lo","hi","pp_cri_str"],"decimals":1}})
    assert v["test"]["or"]["or_cri_str"]=="*OR* = 1.20, 95% CrI [0.85, 1.55]"
    assert v["test"]["pp"]["pp_cri_str"]=="3.4 percentage points, 95% CrI [-1.2, 7.9]"
