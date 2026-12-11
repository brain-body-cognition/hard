"""Source-preserving BIDS tabular readers and explicit sidecar inheritance."""
from pathlib import Path
import gzip
import json
import math
import re
import pyarrow as pa
import pyarrow.csv as csv

def entities(path):
    """Extract BIDS entity tokens from a filename; not a full BIDS validator."""
    return {key:value for key,value in re.findall(r"(?:^|_)([A-Za-z0-9]+)-([A-Za-z0-9+]+)(?=_|\.)",Path(path).name)}

def _folders(root,path):
    root=Path(root).resolve();path=Path(path).resolve()
    rel=path.relative_to(root)
    return root,path,[root.joinpath(*rel.parts[:i]) for i in range(len(rel.parts))]

def inherited_sidecar(root,path,*,suffix="physio"):
    """Resolve source metadata and return the actual contributing relative files."""
    root,path,folders=_folders(root,path);target=entities(path);merged={};used=[]
    for folder in folders:
        candidates=[]
        for side in folder.glob(f"*_{suffix}.json"):
            ent=entities(side)
            if all(target.get(k)==v for k,v in ent.items()):
                candidates.append((len(ent),side))
        # A root sidecar may have no entities (e.g. physio.json).
        bare=folder/f"{suffix}.json"
        if bare.is_file():
            candidates.append((0,bare))
        groups={}
        for specificity,side in candidates:
            groups.setdefault(specificity,[]).append(side)
        for specificity in sorted(groups):
            applicable={}
            for side in sorted(groups[specificity]):
                values=json.loads(side.read_text())
                for key,val in values.items():
                    if key in applicable and applicable[key]!=val:
                        raise ValueError(f"Ambiguous BIDS metadata in equally specific sidecars: {key}")
                    applicable[key]=val
                used.append(str(side.relative_to(root)))
            merged.update(applicable)
    return merged,used

def read_physio(path,*,root=None):
    """Read an unheaded BIDS physiology TSV/TSV.GZ into Arrow, retaining sidecar."""
    path=Path(path)
    if root is None:
        suffix=".tsv.gz" if path.name.endswith(".tsv.gz") else ".tsv"
        meta=json.loads(path.with_name(path.name.removesuffix(suffix)+".json").read_text())
    else:
        meta,_=inherited_sidecar(root,path)
    names=meta["Columns"];rate=meta["SamplingFrequency"];start=meta["StartTime"]
    if (not isinstance(names,list) or not names or any(not isinstance(n,str) or not n for n in names)
        or len(names)!=len(set(names)) or isinstance(rate,bool) or not isinstance(rate,(int,float))
        or not math.isfinite(rate) or rate<=0 or isinstance(start,bool)
        or not isinstance(start,(int,float)) or not math.isfinite(start)):
        raise ValueError(f"Invalid BIDS physiology metadata: {path}")
    opener=gzip.open if path.name.endswith(".gz") else open
    with opener(path,"rb") as f:
        data=csv.read_csv(f,read_options=csv.ReadOptions(column_names=names),
            parse_options=csv.ParseOptions(delimiter="\t"),
            convert_options=csv.ConvertOptions(column_types={n:pa.float64() for n in names},
                                               null_values=["n/a","nan","NaN",""]))
    return data,meta

def matching_events(root,path):
    """Find most specific applicable native BIDS events table."""
    root,path,folders=_folders(root,path);target=entities(path);target.pop("recording",None)
    candidates=[]
    for folder in folders:
        depth=len(folder.relative_to(root).parts)
        for p in [*folder.glob("*_events.tsv"), *([folder/"events.tsv"] if (folder/"events.tsv").is_file() else [])]:
            e=entities(p)
            if all(target.get(k)==v for k,v in e.items()):
                candidates.append((len(e),depth,p))
    if not candidates:return None
    rank=max((n,d) for n,d,_ in candidates)
    best=[p for n,d,p in candidates if (n,d)==rank]
    if len(best)!=1:raise ValueError("Ambiguous equally specific BIDS events files")
    return best[0]

def read_events(path):
    """Read actual BIDS events rows. Unknown duration stays null, not zero."""
    p=Path(path)
    data=csv.read_csv(p,parse_options=csv.ParseOptions(delimiter="\t"),
                        convert_options=csv.ConvertOptions(
                            column_types={"onset":pa.float64(),"duration":pa.float64(),
                                          "response_time":pa.float64()},
                            null_values=["n/a","nan","NaN",""],strings_can_be_null=True))
    if not {"onset","duration"}<=set(data.column_names):
        raise ValueError(f"BIDS events must contain onset and duration: {p}")
    return data
