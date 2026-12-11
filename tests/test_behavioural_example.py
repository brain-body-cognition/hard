import importlib.util
from pathlib import Path
import hard_data

def test_third_domain_archive(tmp_path):
    p=Path(__file__).parents[1]/"examples"/"behavioural_archive.py"
    spec=importlib.util.spec_from_file_location("behavioural_archive",p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    root=m.build(tmp_path/"choice")
    with hard_data.connect(root) as db:
        values=db.execute("SELECT condition_label,count(*),avg(response_time_ms) FROM behaviour_trials JOIN conditions USING(condition_id) GROUP BY 1 ORDER BY 1").fetchall()
        assert values==[("congruent",4,460.0),("incongruent",4,590.0)]
        assert db.execute(p.with_name("behaviour_congruency.sql").read_text()).fetchall()==[(2,125.0)]
        assert db.execute("SELECT count(*) FROM participants").fetchall()==[(2,)]
        citations=hard_data.citations(db,"demo-behaviour")
        assert citations[0]["id"]=="demo-behaviour-tutorial"
        assert "synthetic tutorial data" in citations[0]["title"]
    tables=hard_data.read_release(root)
    report=hard_data.selected_values(tables,{"cost":{"alias":"congruency-cost","fields":["estimate","n"],"decimals":1}})
    assert report["cost"]["estimate"]=="125.0"
    assert report["cost"]["n"]=="2"
    native=hard_data.read_native_manifest(root)
    assert hard_data.verify_file_receipts(root,native["metadata"]["source_receipts"])
