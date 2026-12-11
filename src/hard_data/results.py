"""Canonical analysis results, explicit source context and deterministic manuscript views."""
from collections import defaultdict
from decimal import Decimal
import json
import hashlib
import math
from pathlib import Path
from .schema import table, TABLES
from .sources import stable_id, canonical_json, file_sha256
from .release import release_tables, write_release

RESULT_LINK_RELATIONS = frozenset(("same_underlying_data","recalculation","alternative_analysis","alternative_representation","correction","uses_moments","overlap","synthesizes"))

STATISTICS = set("estimate mean median sd variance se n effective_n event_count exposure_time sum sum_of_squares t f z chi_square p r confidence_interval credible_interval prediction_interval iqr range bayes_factor likelihood_ratio other".split())

def statistic(kind, value=None, **fields):
    """Validate a typed quantity, preserving censoring and uncertainty."""
    if kind not in STATISTICS:
        raise ValueError(f"Unknown statistic: {kind}")
    operator = fields.setdefault("operator", "eq" if value is not None or kind.endswith("_interval") else None)
    if operator not in {None, "eq", "lt", "le", "gt", "ge"}:
        raise ValueError("Unknown statistical operator")
    for key in ("value", "df_num", "df_den", "interval_level", "null_value"):
        v = value if key == "value" else fields.get(key)
        if v is not None and not math.isfinite(float(v)):
            raise ValueError(f"Nonfinite {key}")
    for key in ("df_num", "df_den"):
        if fields.get(key) is not None and fields[key] <= 0:
            raise ValueError("Nonpositive degrees of freedom")
    if fields.get("sidedness") not in (None, "two-sided", "greater", "less", "one-sided"):
        raise ValueError("Invalid sidedness")
    if kind in {"n", "event_count"} and (value is None or value < 0 or int(value) != value):
        raise ValueError("Counts require nonnegative integers")
    if kind == "r" and value is not None and not -1 <= value <= 1:
        raise ValueError("r outside [-1,1]")
    if kind == "p" and value is not None and not 0 <= value <= 1:
        raise ValueError("p outside [0,1]")
    if kind in {"se", "sd", "variance", "f", "chi_square", "bayes_factor",
                "likelihood_ratio", "effective_n", "exposure_time", "sum_of_squares", "iqr", "range"} and value is not None and value < 0:
        raise ValueError(f"Negative {kind}")
    if value is None and not kind.endswith("_interval"):
        if operator is not None or not fields.get("original_report"):
            raise ValueError("Unknown point quantity requires original report and no numerical operator")
    if value is not None and operator is None:
        raise ValueError("Numerical quantity requires an operator")
    if kind.endswith("_interval"):
        lo, hi = fields.get("lower"), fields.get("upper")
        if lo is None or hi is None or math.isnan(float(lo)) or math.isnan(float(hi)) or lo > hi:
            raise ValueError("Invalid interval")
        if not math.isfinite(lo) or not math.isfinite(hi):
            side=fields.get("sidedness")
            if not ((side=="greater" and math.isfinite(lo) and hi==math.inf) or
                    (side=="less" and lo==-math.inf and math.isfinite(hi))):
                raise ValueError("Infinite bounds require explicit one-sided interval")
        if not 0 < fields.get("interval_level",0) < 1:
            raise ValueError("Interval level must be proportion")
        if value is not None or operator != "eq":
            raise ValueError("Intervals are not censored point estimates")
        if fields.get("interval_type") not in (None,kind.removesuffix("_interval")):
            raise ValueError("Interval type conflicts with statistic")
    elif fields.get("lower") is not None or fields.get("upper") is not None:
        raise ValueError("Use a typed interval statistic")
    return dict(statistic_type=kind,value=value,**fields)

class ResultWriter:
    """Append canonical rows to an existing study or a small standalone archive.

    The caller defines design and outcome; no inference from statistical column labels.
    IDs use scoped caller-selected keys, not numeric values or insertion order.
    """
    def __init__(self, rows=None):
        self.rows = rows if rows is not None else defaultdict(list)

    def add(self, relation, /, **row):
        self.rows.setdefault(relation,[]).append(row)
        return row

    def result(self, *, alias, measurement_id, sample_id, contrast_id=None,
               statistics=(), result_type="effect", source_id=None, source_locator=None,
               derivation_id=None, result_key=None, **fields):
        if not alias or not (source_id or derivation_id):
            raise ValueError("An alias and source or derivation are required")
        if source_id and not (source_locator or fields.get("locator_unavailable_reason")):
            raise ValueError("Reported or imported result requires explicit source locator or reason unavailable")
        # Logical identity uses available provenance; an unversioned source remains unversioned.
        def lookup(relation,key,value):
            if value is None: return None
            matches=[r for r in self.rows.get(relation, []) if r[key]==value]
            if len(matches)!=1: raise ValueError(f"Unresolved {relation} identity: {value}")
            return matches[0]
        def source(sid):
            r=lookup("sources","source_id",sid)
            return None if r is None else {k:r.get(k) for k in ("source_id","revision","sha256","url","local_ref")}
        d=lookup("derivations","derivation_id",derivation_id)
        # Canonicalize absent and explicit-null optional fields.
        d=table("derivations",[d]).to_pylist()[0] if d is not None else None
        if d and d.get("executed_at") is not None:
            d["executed_at"]=d["executed_at"].isoformat()
        inputs=table("derivation_inputs",[r for r in self.rows.get("derivation_inputs",[])
                                           if r["derivation_id"]==derivation_id]).to_pylist()
        run_id=stable_id("analysis-run",source(source_id),d,
                         source(d.get("code_source_id")) if d else None,
                         source(d.get("output_source_id")) if d else None,
                         sorted([dict(r, pinned_source=source(r.get("source_id"))) for r in inputs],
                                 key=canonical_json))
        context={k:fields.get(k) for k in ("condition_id","timepoint","estimation_parameter","estimate_scale",
                      "standardization","model_description","test_method")}
        rid=stable_id("result",run_id,source_locator,sample_id,measurement_id,contrast_id,result_type,context,result_key)
        if any(r["result_id"]==rid for r in self.rows.get("results",[])):
            raise ValueError("Scientific result collision; use a distinct result_key or derivation")
        quantities=[]
        for quantity in statistics:
            q=dict(quantity)
            if derivation_id: q.setdefault("derivation_id",derivation_id)
            kind=q.pop("statistic_type")
            q=statistic(kind,**q)
            qualifiers={k:q.get(k) for k in ("statistic_type","unit","operator","sidedness",
                         "interval_level","interval_type","interval_method","count_unit","null_value",
                         "assertion_id","derivation_id")}
            sid=stable_id("result-statistic",rid,qualifiers)
            if any(old["statistic_id"]==sid for old in quantities):
                raise ValueError("Duplicate semantic statistic")
            quantities.append(dict(statistic_id=sid,result_id=rid,**q))
        self.add("results",result_id=rid,measurement_id=measurement_id,sample_id=sample_id,
                 contrast_id=contrast_id,result_type=result_type,result_source_id=source_id,result_alias=alias,
                 source_locator=source_locator,derivation_id=derivation_id,run_id=run_id,result_key=result_key,**fields)
        for q in quantities: self.add("result_statistics",**q)
        return rid

    def save_cells(self, *, cells, covariances=(), **context):
        """Save joint condition summaries. Caller provides actual n, alignment and covariance."""
        rid=self.result(result_type="condition_summary",**context)
        moments={}
        for i,cell in enumerate(cells):
            c=dict(cell)
            cid=c["condition_id"]
            if cid in moments: raise ValueError("Duplicate condition")
            mid=stable_id("moment",rid,cid)
            moments[cid]=mid
            self.add("condition_moments",moment_id=mid,result_id=rid,sample_id=context["sample_id"],
                     cell_order=i,**c)
        for cov in covariances:
            c=dict(cov)
            a,b=c.pop("condition_id_a"),c.pop("condition_id_b")
            ma,mb=sorted((moments[a],moments[b]))
            cid=stable_id("condition-covariance",ma,mb,c["covariance_type"],c["statistic_type"])
            self.add("condition_covariances",covariance_id=cid,moment_id_a=ma,moment_id_b=mb,
                     derivation_id=context.get("derivation_id"),**c)
        return rid

    def tables(self):
        return {name:table(name,rows) for name,rows in self.rows.items()}

    def release(self, path, *, release_id, archive_name, revision, manifest_source_id):
        tables=self.tables()
        coverage={n:"present" if n in tables and len(tables[n]) else "not_collected"
                  for n in TABLES if n not in ("releases","release_coverage")}
        return write_release(path, release_tables(tables,release_id=release_id,
         archive_name=archive_name,version=revision,revision=revision,distribution="private",
         manifest_source_id=manifest_source_id,coverage=coverage))

def broom_ttest(row, *, df_is_denominator=True, conf_level=None, sidedness=None, unit=None, null_value=None):
    """Map broom::tidy(t.test(...)) and explicit native fit metadata."""
    if "t-test" not in str(row.get("method","")).lower():
        raise ValueError("Only an actual broom t-test is supported")
    native_side=row.get("alternative")
    if native_side=="two.sided": native_side="two-sided"
    if sidedness=="two.sided": sidedness="two-sided"
    if sidedness is not None and native_side is not None and sidedness!=native_side:
        raise ValueError("Conflicting alternative")
    sidedness=sidedness or native_side
    null_value=row.get("null.value",null_value)
    conf_level=row.get("conf.level",conf_level)
    if row.get("estimate1") is not None or row.get("estimate2") is not None:
        raise ValueError("Map group-specific estimates to explicit condition moments before importing")
    out=[]
    if row.get("estimate") is not None:
        out.append(statistic("estimate",row["estimate"],unit=unit,original_report="estimate"))
    out.append(statistic("t",row["statistic"],df_den=row.get("parameter") if df_is_denominator else None,
                         sidedness=sidedness,null_value=null_value,original_report="statistic; parameter"))
    out.append(statistic("p",row["p.value"],sidedness=sidedness,null_value=null_value,original_report="p.value"))
    if row.get("conf.low") is not None and row.get("conf.high") is not None:
        if conf_level is None: raise ValueError("Actual confidence level required")
        out.append(statistic("confidence_interval",lower=row["conf.low"],upper=row["conf.high"],
                             interval_level=conf_level,interval_type="confidence",sidedness=sidedness,
                             unit=unit,original_report="conf.low; conf.high"))
    if row.get("n_pairs") is not None:
        n=row["n_pairs"]
        if "paired" not in str(row["method"]).lower():
            raise ValueError("n_pairs applies to paired tests")
        if row.get("parameter") is not None and n!=row["parameter"]+1:
            raise ValueError("Actual paired count conflicts with paired t-test df")
        out.append(statistic("n",n,count_unit="participant",original_report="n_pairs"))
    return out

def wide_results(tables):
    """Convenience view, only expose unambiguous statistic fields. Canonical storage stays long."""
    grouped=defaultdict(list)
    for q in tables["result_statistics"].to_pylist(): grouped[q["result_id"]].append(q)
    output=[]
    for row in tables["results"].to_pylist():
        out=dict(row)
        for kind in STATISTICS:
            matches=[q for q in grouped[row["result_id"]] if q["statistic_type"]==kind]
            if len(matches)==1:
                out[kind]=matches[0]["value"]
                for field in ("lower","upper","df_den","df_num","operator","unit","interval_level","interval_type","interval_method","sidedness"):
                    if matches[0][field] is not None: out[kind+"_"+field]=matches[0][field]
        output.append(out)
    return output

def selected_values(tables, selection, *, receipt=None):
    """Resolve explicit result IDs and statistic types to nested manuscript names.

    Selection maps dotted output keys to result_id, statistic_type, optional statistic_id,
    field (value/lower/upper/df), multiplier, decimals. Refuse ambiguous/missing quantities.
    """
    by_result=defaultdict(list)
    for row in tables["result_statistics"].to_pylist(): by_result[row["result_id"]].append(row)
    output={}
    expanded={}
    for prefix,req in selection.items():
        if "fields" not in req:
            if prefix in expanded: raise ValueError(f"{prefix}: duplicate output selection")
            expanded[prefix]=req
            continue
        base={k:v for k,v in req.items() if k!="fields"}
        mapping={
            "estimate":("estimate","value"), "se":("se","value"), "t":("t","value"),
            "df":("t","df_den"), "p":("p","value"), "n":("n","value"),
            "or":("estimate","value"), "est":("estimate","value"),
            "lo":("credible_interval","lower"), "hi":("credible_interval","upper"),
            "ci":("confidence_interval","interval"), "or_cri_str":("credible_interval","or_cri_str"),
            "pp_cri_str":("credible_interval","pp_cri_str")}
        for name in req["fields"]:
            kind,field=mapping[name]
            item=dict(base,statistic_type=kind,field=field)
            if name in ("n","df"): item["decimals"]=0
            if name=="p": item["decimals"]=3
            key=prefix+"."+name
            if key in expanded: raise ValueError(f"{key}: duplicate output selection")
            if name=="or": item["required_unit"]="odds_ratio"
            if name=="est" and "pp_cri_str" in req["fields"]: item["required_unit"]="percentage_point"
            expanded[key]=item
    for name, request in sorted(expanded.items()):
        if "result_id" in request and "alias" in request:
            raise ValueError(f"{name}: specify result ID or alias, not both")
        if "alias" in request:
            matches=[r for r in tables["results"].to_pylist() if r["result_alias"]==request["alias"]
                     and all(r[k]==request[k] for k in ("sample_id","measurement_id","contrast_id","condition_id","timepoint","run_id") if k in request)]
            if len(matches)!=1:
                raise ValueError(f"{name}: expected exactly one result alias, found {len(matches)}")
            rid=matches[0]["result_id"]
        else: rid=request["result_id"]
        kind=request["statistic_type"]
        found=[q for q in by_result[rid] if q["statistic_type"]==kind
               and ("statistic_id" not in request or q["statistic_id"]==request["statistic_id"])]
        if len(found)!=1:
            raise ValueError(f"{name}: expected exactly one statistic, found {len(found)}")
        q=found[0]; field=request.get("field","value")
        if "required_unit" in request and q["unit"]!=request["required_unit"]:
            raise ValueError(f"{name}: incorrect unit for labelled quantity")
        def row_digest(row):
            serial={k: ("Infinity" if v>0 else "-Infinity")
                    if isinstance(v,float) and math.isinf(v) else v for k,v in row.items()}
            return hashlib.sha256(canonical_json(serial).encode("utf8")).hexdigest()
        if receipt is not None:
            result=next(r for r in tables["results"].to_pylist() if r["result_id"]==rid)
            receipt[name]={"result_id":rid,"statistic_id":q["statistic_id"],
                           "result_sha256":row_digest(result),"statistic_sha256":row_digest(q)}
        if "multiplier" in request: raise ValueError("Unlabelled multiplier is not a unit conversion")
        decimals=request.get("decimals")
        def display(v,places=decimals):
            if v is None: raise ValueError(f"{name}: missing value")
            if isinstance(v,float) and math.isinf(v): return "-∞" if v<0 else "∞"
            return format(Decimal(str(v)),f'.{places}f') if places is not None else str(v)
        if field in ("interval","or_cri_str","pp_cri_str"):
            if q["interval_level"] is None or q["lower"] is None or q["upper"] is None:
                raise ValueError(f"{name}: missing interval")
            label={"confidence":"CI","credible":"CrI","prediction":"PI"}[q["statistic_type"].removesuffix("_interval")]
            val=f'{100*q["interval_level"]:g}% {label} [{display(q["lower"])}, {display(q["upper"])}]'
            if field!="interval":
                ests=[v for v in by_result[rid] if v["statistic_type"]=="estimate"]
                if len(ests)!=1: raise ValueError("Formatted interval requires one estimate")
                unit="odds_ratio" if field=="or_cri_str" else "percentage_point"
                if kind!="credible_interval" or ests[0]["unit"]!=unit or q["unit"]!=unit:
                    raise ValueError("Incorrect interval type or unit for interval style")
                if ests[0]["operator"] not in (None,"eq"):
                    raise ValueError("Composite interval style requires an exact estimate; select censored estimate separately")
                if receipt is not None:
                    receipt[name]["estimate_statistic_id"]=ests[0]["statistic_id"]
                    receipt[name]["estimate_statistic_sha256"]=row_digest(ests[0])
                prefix=f'*OR* = {display(ests[0]["value"])}' if field=="or_cri_str" else f'{display(ests[0]["value"])} percentage points'
                val=prefix+", "+val
        else:
            if field not in ("value","lower","upper","df_den","df_num","unit","operator","original_report","interval_level","interval_type","interval_method","null_value"):
                raise ValueError(f"{name}: unsupported field")
            val=q[field]
            if val is None: raise ValueError(f"{name}: missing {field}")
            if field=="value" and kind=="p" and decimals is not None:
                operator=q["operator"] or "eq"
                threshold=10**(-decimals)
                if operator=="eq" and val<threshold:
                    val="< "+display(threshold)
                elif operator!="eq":
                    # Never round a reported bound to zero.
                    bound=str(val)
                    val={"lt":"<","le":"≤","gt":">","ge":"≥"}[operator]+" "+bound
                else: val=display(val)
            elif field=="value" and q["operator"] not in (None,"eq"):
                val={"lt":"<","le":"≤","gt":">","ge":"≥"}[q["operator"]]+" "+str(val)
            elif decimals is not None: val=display(val)
        parts=name.split("."); cursor=output
        for key in parts[:-1]:
            if not key or key in cursor and not isinstance(cursor[key],dict):
                raise ValueError(f"{name}: conflicting output path")
            cursor=cursor.setdefault(key,{})
        if not parts[-1] or parts[-1] in cursor: raise ValueError(f"{name}: conflicting output path")
        cursor[parts[-1]]=val
    return output

def export_variables(tables, selection, output):
    """Emit deterministic YAML (JSON is valid YAML 1.2); no extra runtime dependency."""
    receipt={}
    Path(output).write_text(json.dumps(selected_values(tables, selection, receipt=receipt),indent=2,sort_keys=True,allow_nan=False)+"\n")
    releases=tables.get("releases")
    from . import __version__, SCHEMA_FINGERPRINT
    Path(str(output)+".receipt.json").write_text(json.dumps({
        "release_ids": [r["release_id"] for r in releases.to_pylist()] if releases is not None else [],
        "schema_fingerprint":SCHEMA_FINGERPRINT,"package_version":__version__,
        "output_sha256":file_sha256(output),
        "recipe_id":stable_id("selection",selection),"export_version":2,"selected":receipt},
        indent=2,sort_keys=True)+"\n")
    return Path(output)

