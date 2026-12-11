"""Resolve cited works from canonical source links; render with standard CSL tools."""
from __future__ import annotations
import json
from importlib.resources import as_file, files
from pathlib import Path
import shutil
import subprocess
import tempfile

def _values(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)

def _doi(value):
    if not value:
        return None
    value=str(value).strip()
    for prefix in ("https://doi.org/","http://doi.org/","https://dx.doi.org/","doi:"):
        if value.lower().startswith(prefix):
            value=value[len(prefix):]
            break
    return value.casefold()

def _selection(con, datasets, dataset_id, study_id):
    requested=list(datasets)+_values(dataset_id)
    studies=list(dict.fromkeys(_values(study_id)))
    if not requested and not studies:
        requested=[r[0] for r in con.execute("SELECT dataset_id FROM datasets ORDER BY dataset_id").fetchall()]
    resolved=[]
    for key in requested:
        if not isinstance(key,str) or not key:
            raise ValueError("Dataset selectors must be nonempty strings")
        exact=con.execute("SELECT dataset_id FROM datasets WHERE dataset_id=?", [key]).fetchall()
        if exact:
            matches=exact
        else:
            matches=con.execute(
                "SELECT DISTINCT dataset_id FROM dataset_aliases WHERE source_namespace=? OR source_id=?",
                [key,key]).fetchall()
        if not matches:
            raise KeyError(f"Unknown dataset: {key}")
        if len(matches)!=1:
            raise ValueError(f"Ambiguous dataset alias: {key}; use a canonical dataset ID")
        if matches[0][0] not in resolved:
            resolved.append(matches[0][0])
    for key in studies:
        if not isinstance(key,str) or not key:
            raise ValueError("Study selectors must be nonempty strings")
        if not con.execute("SELECT 1 FROM studies WHERE study_id=?", [key]).fetchone():
            raise KeyError(f"Unknown study: {key}")
    return resolved,studies

def _dataset_publications(con, dataset):
    # Only direct publication sources and explicit links from exact source snapshots.
    return {r[0] for r in con.execute("""
        SELECT DISTINCT publication_id FROM sources
          WHERE dataset_id=? AND publication_id IS NOT NULL
        UNION
        SELECT DISTINCT s.publication_id FROM dataset_versions v
          JOIN source_links l ON l.from_source_id=v.source_id
          JOIN sources s ON s.source_id=l.to_source_id
          WHERE v.dataset_id=? AND l.relation IN ('References','IsDescribedBy','IsReferencedBy')
          AND s.publication_id IS NOT NULL
        """,[dataset,dataset]).fetchall()}

def _study_publications(con, study):
    return {r[0] for r in con.execute("""
        SELECT DISTINCT s.publication_id FROM study_sources ss
        JOIN sources s USING(source_id)
        WHERE ss.study_id=? AND s.publication_id IS NOT NULL
        """,[study]).fetchall()}

def _read_csl(con, ids):
    works=[]
    seen={}
    for publication in sorted(ids):
        row=con.execute("SELECT citation, title, doi, publication_year, url FROM publications WHERE publication_id=?",[publication]).fetchone()
        if row is None:
            raise ValueError(f"Missing canonical publication: {publication}")
        citation,title,doi,year,url=row
        if not citation:
            raise ValueError(f"Publication {publication} has no structured CSL JSON citation")
        try:
            work=json.loads(citation)
        except (TypeError,json.JSONDecodeError) as exc:
            raise ValueError(f"Publication {publication} has non-CSL citation text; preserve and convert its source metadata first") from exc
        if not isinstance(work,dict) or work.get("id")!=publication or not isinstance(work.get("type"),str) or not work["type"]:
            raise ValueError(f"Publication {publication} requires a CSL JSON object with matching canonical id and type")
        if doi and work.get("DOI") and _doi(doi)!=_doi(work["DOI"]):
            raise ValueError(f"Publication {publication} has conflicting DOI metadata")
        work=dict(work)
        # Typed canonical values are verified metadata, not inferred from a prose reference.
        for key,value in (("title",title),("DOI",doi),("URL",url)):
            if value and not work.get(key):
                work[key]=value
        if year is not None and not work.get("issued"):
            work["issued"]={"date-parts":[[year]]}
        identity=_doi(work.get("DOI"))
        if identity is not None and identity in seen:
            prior=seen[identity]
            # Distinct IDs may refer to the same DOI. Suppress only equivalent records.
            def comparable(item):
                item={k:v for k,v in item.items() if k!="id"}
                item["DOI"]=_doi(item.get("DOI"))
                if _doi(item.get("URL"))==identity:
                    item["URL"]="https://doi.org/"+identity
                return item
            if comparable(prior)!=comparable(work):
                raise ValueError(f"Conflicting CSL records for DOI {identity}: {prior['id']} and {publication}")
            continue
        if identity is not None:
            seen[identity]=work
        works.append(work)
    return works

def _with_connection(connection_or_root, fn):
    if hasattr(connection_or_root,"execute"):
        return fn(connection_or_root)
    from .release import connect
    # Only common relations are needed; read_release verifies their manifest.
    with connect(connection_or_root,include_native=False) as con:
        return fn(con)

def citations(connection_or_root, *datasets, dataset_id=None, study_id=None):
    """Retrieve exact linked works as CSL JSON objects, deduplicated by work identity.

    Dataset selectors are canonical IDs or exact unambiguous archive aliases.
    Study selectors are canonical study IDs. No selectors means all datasets.
    Missing/ambiguous selectors or missing structured reference metadata raise.
    """
    def run(con):
        ds,st=_selection(con,datasets,dataset_id,study_id)
        ids=set()
        for key in ds:
            selected=_dataset_publications(con,key)
            if not selected:
                raise ValueError(f"No linked bibliographic works for dataset {key}")
            ids.update(selected)
        for key in st:
            selected=_study_publications(con,key)
            if not selected:
                raise ValueError(f"No linked bibliographic works for study {key}")
            ids.update(selected)
        return _read_csl(con,ids)
    return _with_connection(connection_or_root,run)

def _dataset_urls(con, datasets, dataset_id, study_id):
    ds,st=_selection(con,datasets,dataset_id,study_id)
    if st:
        raise ValueError("format='url' selects datasets; use citations(..., study_id=...) for study publications")
    result={}
    for key in ds:
        locators={r[0] for r in con.execute("""
          SELECT coalesce(c.url,c.local_ref) FROM dataset_versions v
          JOIN source_links l ON l.from_source_id=v.source_id
          JOIN sources c ON c.source_id=l.to_source_id
          WHERE v.dataset_id=? AND c.source_type='citation_locator'
          AND l.relation='IsReferencedBy'
          """,[key]).fetchall() if r[0]}
        if not locators:
            row=con.execute("SELECT dataset_doi FROM datasets WHERE dataset_id=?",[key]).fetchone()
            if row and row[0]:
                locators={"https://doi.org/"+_doi(row[0])}
            else:
                locators={r[0] for r in con.execute("""
                    SELECT coalesce(s.url,s.local_ref) FROM dataset_versions v
                    JOIN sources s USING(source_id) WHERE v.dataset_id=?""",[key]).fetchall() if r[0]}
        if len(locators)!=1:
            raise ValueError(f"Dataset {key} has missing or ambiguous citation locators")
        result[key]=next(iter(locators))
    return result

def _render(works, format):
    if not works:
        return ""
    pandoc=shutil.which("pandoc")
    if not pandoc:
        raise RuntimeError("APA and BibTeX formatting require Pandoc; use citations() or format='csljson' without it")
    payload=json.dumps(works,ensure_ascii=False)
    if format=="bibtex":
        # BibLaTeX retains dataset type, version and DOI that plain BibTeX drops.
        args=[pandoc,"-f","csljson","-t","biblatex","--wrap=none"]
        return subprocess.run(args,input=payload,text=True,encoding="utf-8",capture_output=True,check=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix="hard-citations-") as tmp:
        bib=Path(tmp)/"references.json"
        bib.write_text(payload,encoding="utf-8")
        with as_file(files("hard_data").joinpath("data/apa.csl")) as style:
            args=[pandoc,"--citeproc","--csl",str(style),"--bibliography",str(bib),
                  "-f","markdown","-t","markdown_strict","--wrap=none"]
            return subprocess.run(args,input="---\nnocite: '@*'\n---\n",text=True,
                                  encoding="utf-8",capture_output=True,check=True).stdout.strip()

def cite(connection_or_root, *datasets, format="apa", dataset_id=None, study_id=None):
    """Format linked references as APA Markdown, BibLaTeX-compatible BibTeX,
    CSL JSON, or exact dataset citation locators. Pandoc is optional except
    for APA and BibTeX formatting.
    """
    if format=="url":
        return _with_connection(connection_or_root,
            lambda con:_dataset_urls(con,datasets,dataset_id,study_id))
    if format not in ("apa","bibtex","csljson"):
        raise ValueError("format must be 'apa', 'bibtex', 'csljson' or 'url'")
    works=citations(connection_or_root,*datasets,dataset_id=dataset_id,study_id=study_id)
    if format=="csljson":
        return json.dumps(works,ensure_ascii=False,indent=2)
    return _render(works,format)
