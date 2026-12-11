import json
import shutil
from pathlib import Path
import pytest
import hard_data
from test_hard_data import records

def _archive(tmp_path):
    works=json.loads((Path(__file__).parent/"fixtures"/"citations.csl.json").read_text())
    pub={w["id"]:w for w in works}
    publications=[dict(publication_id=i,title=w["title"],doi=w.get("DOI"),
                       citation=json.dumps(w),url=w.get("URL"),
                       publication_year=w["issued"]["date-parts"][0][0])
                  for i,w in pub.items()]
    datasets=[dict(dataset_id="bidmc",name="BIDMC"),dict(dataset_id="openneuro:ds003872",name="Reading Brain L2"),dict(dataset_id="apnea_ecg",name="Apnea-ECG")]
    sources=[dict(source_id="snapshot1",source_type="dataset",dataset_id="bidmc",access="public",url="https://physionet.org/content/bidmc/1.0.0/"),
             dict(source_id="snapshot2",source_type="dataset",dataset_id="openneuro:ds003872",access="public",url="https://openneuro.org/datasets/ds003872/versions/1.0.0"),
             dict(source_id="snapshot3",source_type="dataset",dataset_id="apnea_ecg",access="public",url="https://physionet.org/content/apnea-ecg/1.0.0/"),
             dict(source_id="manifest",source_type="manifest",access="public")]
    sources += [dict(source_id="cite:"+i,source_type="publication",publication_id=i,access="public") for i in pub]
    links={"snapshot1":["pimentel2018bidmcdata","pimentel2017respiratoryrate","pollard2026physionet"],
           "snapshot2":["li2021readingbrainl2","li2019readingcomprehension","follmer2018stem"], "snapshot3":["penzel2000apneaecgdb","penzel2000apneaecg","pollard2026physionet"]}
    tables=records(datasets=datasets,sources=sources,publications=publications,
      dataset_versions=[dict(dataset_version_id="v1",dataset_id="bidmc",source_id="snapshot1",version="1.0.0"),
                        dict(dataset_version_id="v2",dataset_id="openneuro:ds003872",source_id="snapshot2",version="1.0.0"),
                        dict(dataset_version_id="v3",dataset_id="apnea_ecg",source_id="snapshot3",version="1.0.0")],
      dataset_aliases=[dict(dataset_id="bidmc",archive_name="harp",source_namespace="shared",source_id="snapshot1"),
                       dict(dataset_id="openneuro:ds003872",archive_name="hera",source_namespace="shared",source_id="snapshot2"),
                       dict(dataset_id="openneuro:ds003872",archive_name="hera",source_namespace="reading_brain_l2",source_id="snapshot2")],
      studies=[dict(study_id="reading-study"),dict(study_id="other")],
      study_sources=[dict(study_id="reading-study",source_id="cite:li2019readingcomprehension",relation="References"),
                     dict(study_id="reading-study",source_id="snapshot2",relation="IsDerivedFrom"),
                     dict(study_id="other",source_id="cite:pollard2026physionet",relation="References")],
      source_links=[dict(from_source_id=s,to_source_id="cite:"+i,relation="References") for s,ids in links.items() for i in ids])
    states={n:"present" if n in tables and len(tables[n]) else "not_collected"
            for n in hard_data.TABLES if n not in ("releases","release_coverage")}
    return hard_data.write_release(tmp_path/"archive",hard_data.release_tables(tables,release_id="citation-demo",
        archive_name="citation-demo",version="1",distribution="public",manifest_source_id="manifest",coverage=states))

def test_exact_dataset_and_study_selection(tmp_path):
    root=_archive(tmp_path)
    with hard_data.connect(root) as con:
        harp=hard_data.citations(con,"bidmc")
        assert {w["id"] for w in harp}=={"pimentel2018bidmcdata","pimentel2017respiratoryrate","pollard2026physionet"}
        data=next(w for w in harp if w["type"]=="dataset")
        assert data["version"]=="1.0.0" and data["DOI"]=="10.13026/C2208R" and len(data["author"])==7
        hera=hard_data.citations(con,"reading_brain_l2")
        assert {w["id"] for w in hera}=={"li2021readingbrainl2","li2019readingcomprehension","follmer2018stem"}
        assert len(hard_data.citations(con,"bidmc","reading_brain_l2","bidmc"))==6
        assert len(hard_data.citations(con,"bidmc","apnea_ecg"))==5
        assert len(hard_data.citations(con,study_id="reading-study"))==1
        assert hard_data.cite(con,"reading_brain_l2",format="url")=={"openneuro:ds003872":"https://openneuro.org/datasets/ds003872/versions/1.0.0"}
        with pytest.raises(KeyError,match="Unknown dataset"):hard_data.citations(con,"missing")
        with pytest.raises(ValueError,match="Ambiguous dataset alias"):hard_data.citations(con,"shared")
        with pytest.raises(KeyError,match="Unknown study"):hard_data.citations(con,study_id="unknown")
    assert len(json.loads(hard_data.cite(root,format="csljson")))==8

@pytest.mark.skipif(not shutil.which("pandoc"),reason="Pandoc optional CSL formatting")
def test_standard_rendering(tmp_path):
    root=_archive(tmp_path)
    apa=hard_data.cite(root,"bidmc",format="apa")
    assert "Pimentel" in apa and "Pollard" in apa and "10.13026/C2208R" in apa
    bib=hard_data.cite(root,"bidmc","reading_brain_l2",format="bibtex")
    assert "@dataset{pimentel2018bidmcdata" in bib and "version = {1.0.0}" in bib
    assert "doi = {10.13026/C2208R}" in bib and bib.count("@article{pollard2026physionet")==1


def test_missing_and_non_csl(tmp_path):
    root=_archive(tmp_path)
    with hard_data.connect(root) as con:
        con.execute("CREATE TEMP TABLE pub_override AS SELECT * FROM publications")
        con.execute("DROP VIEW publications")
        con.execute("ALTER TABLE pub_override RENAME TO publications")
        con.execute("UPDATE publications SET citation='Original unstructured citation' WHERE publication_id='pimentel2018bidmcdata'")
        with pytest.raises(ValueError,match="non-CSL citation text"):
            hard_data.citations(con,"bidmc")
        con.execute("UPDATE publications SET citation=NULL WHERE publication_id='pimentel2018bidmcdata'")
        with pytest.raises(ValueError,match="no structured CSL JSON citation"):
            hard_data.citations(con,"bidmc")
