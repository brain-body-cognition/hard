"""Conformance checks on typed Arrow relations and scientific scopes."""
import json
import math
import re
from collections import defaultdict
import duckdb
from .schema import SCHEMAS, CONTRACT, TABLES, complete_tables
from .native import validate_hed
from .provenance import parse_scope, validate_scopes

class ValidationError(ValueError):
    def __init__(self, issues):
        self.issues = tuple(issues)
        super().__init__("\n".join(self.issues))

def _q(name):
    return '"' + name.replace('"', '""') + '"'

# These relations may contain millions of trials or linked outcomes. Check
# their scientific scopes in the engine rather than duplicating all Arrow
# columns as Python objects.
LARGE_RELATIONS = frozenset({"observation_units","events","outcomes","outcome_links","assignments"})

def _check_large(db,fail,tables):
    def bad(name,query,detail):
        if db.execute(query).fetchall():
            fail(name,detail)
    bad("observation_units","""
        SELECT 1 FROM hard_data_observation_units u
        JOIN hard_data_dataset_versions v USING(dataset_version_id)
        WHERE u.dataset_id<>v.dataset_id LIMIT 1
    ""","version/dataset mismatch")
    bad("observation_units","""
        SELECT 1 FROM hard_data_observation_units u
        JOIN hard_data_participant_records p USING(participant_record_id)
        WHERE u.dataset_id<>p.dataset_id OR
              (u.participant_id IS NOT NULL AND p.participant_id IS NOT NULL
               AND u.participant_id<>p.participant_id)
        LIMIT 1
    ""","record/person scope mismatch")
    bad("observation_units","""
        SELECT 1 FROM hard_data_observation_units
        WHERE session_id IS NOT NULL AND participant_id IS NULL LIMIT 1
    ""","session requires identified participant")
    # Explicitly compare compatible non-null parent scopes.
    parent_mismatch = " OR ".join(
        f"(u.{c} IS NOT NULL AND p.{c} IS NOT NULL AND u.{c}<>p.{c})"
        for c in ("dataset_id","dataset_version_id","participant_id","session_id","experiment_id"))
    bad("observation_units",f"""
        SELECT 1 FROM hard_data_observation_units u
        JOIN hard_data_observation_units p ON u.parent_observation_unit_id=p.observation_unit_id
        WHERE {parent_mismatch} LIMIT 1
    ""","parent context mismatch")
    # This recursive relation contains only documented parent edges. It
    # allows a clock belonging to an ancestor acquisition to serve a trial.
    # Traversal stops immediately at a repeated node.
    db.execute("""
        CREATE TEMP TABLE hard_data_context_ancestors AS
        WITH RECURSIVE edges(child,ancestor,path,cycle) AS (
            SELECT observation_unit_id,parent_observation_unit_id,
                   [observation_unit_id,parent_observation_unit_id],
                   observation_unit_id=parent_observation_unit_id
            FROM hard_data_observation_units
            WHERE parent_observation_unit_id IS NOT NULL
            UNION ALL
            SELECT e.child,p.parent_observation_unit_id,
                   list_append(e.path,p.parent_observation_unit_id),
                   list_contains(e.path,p.parent_observation_unit_id)
            FROM edges e JOIN hard_data_observation_units p
                 ON e.ancestor=p.observation_unit_id
            WHERE p.parent_observation_unit_id IS NOT NULL AND NOT e.cycle
        )
        SELECT child,ancestor,cycle FROM edges
    """)
    bad("observation_units","SELECT 1 FROM hard_data_context_ancestors WHERE cycle LIMIT 1","cyclic parent relation")
    bad("events","""
        SELECT 1 FROM hard_data_events e JOIN hard_data_time_references t USING(time_reference_id)
        WHERE e.observation_unit_id<>t.observation_unit_id
          AND NOT EXISTS (SELECT 1 FROM hard_data_context_ancestors a
                          WHERE a.child=e.observation_unit_id
                            AND a.ancestor=t.observation_unit_id)
        LIMIT 1
    ""","event clock is outside its observation context")
    bad("events","""
        SELECT 1 FROM hard_data_events e JOIN hard_data_time_references t USING(time_reference_id)
        WHERE t.time_unit NOT IN ('s','second','seconds')
          AND (t.time_scale IS NULL OR t.time_scale<=0) LIMIT 1
    ""","clock conversion to seconds not established")
    bad("events","SELECT 1 FROM hard_data_events WHERE NOT isfinite(onset) LIMIT 1","nonfinite onset")
    bad("events","SELECT 1 FROM hard_data_events WHERE duration IS NOT NULL AND (NOT isfinite(duration) OR duration<0) LIMIT 1","invalid duration")
    bad("events","SELECT 1 FROM hard_data_events WHERE response_time IS NOT NULL AND NOT isfinite(response_time) LIMIT 1","invalid response time")
    for name in ("observation_units","outcomes"):
        bad(name,f"SELECT 1 FROM hard_data_{name} WHERE NOT json_valid(native_record_key) LIMIT 1","invalid JSON in native_record_key")
    bad("outcomes","SELECT 1 FROM hard_data_outcomes WHERE observation_unit_id IS NULL AND sample_id IS NULL LIMIT 1","missing observation/sample scope")
    bad("outcomes","SELECT 1 FROM hard_data_outcomes WHERE value IS NOT NULL AND value_text IS NOT NULL LIMIT 1","numeric and text values mutually exclusive")
    bad("outcomes","SELECT 1 FROM hard_data_outcomes WHERE value IS NOT NULL AND NOT isfinite(value) LIMIT 1","nonfinite outcome")
    bad("outcome_links","""
        SELECT 1 FROM hard_data_outcome_links l JOIN hard_data_assignments a USING(assignment_id)
        WHERE a.observation_unit_id IS NOT NULL
          AND a.observation_unit_id<>l.observation_unit_id LIMIT 1
    ""","assignment context mismatch")
    bad("assignments","""
        SELECT 1 FROM hard_data_assignments
        WHERE observation_unit_id IS NULL AND sample_id IS NULL AND participant_record_id IS NULL LIMIT 1
    ""","missing assignment target")
    bad("assignments","""
        SELECT 1 FROM hard_data_assignments a JOIN hard_data_observation_units u USING(observation_unit_id)
        WHERE a.participant_record_id IS NOT NULL AND u.participant_record_id IS NOT NULL
          AND a.participant_record_id<>u.participant_record_id LIMIT 1
    ""","record scope mismatch")
    bad("assignments","""
        SELECT 1 FROM hard_data_assignments a JOIN hard_data_observation_units u USING(observation_unit_id)
        JOIN hard_data_conditions c USING(condition_id)
        WHERE (c.experiment_id IS NOT NULL AND u.experiment_id IS NOT NULL AND c.experiment_id<>u.experiment_id)
           OR (c.dataset_id IS NOT NULL AND u.dataset_id IS NOT NULL AND c.dataset_id<>u.dataset_id)
        LIMIT 1
    ""","condition context mismatch")
    bad("assignments","""
        SELECT 1 FROM hard_data_assignments a JOIN hard_data_samples s USING(sample_id)
        JOIN hard_data_conditions c USING(condition_id)
        WHERE s.study_id<>c.study_id LIMIT 1
    ""","sample study mismatch")
    # Provenance can refer to a high-cardinality relation. Verify its
    # complete single-column primary key without constructing row indices.
    for source in ("assertions","derivation_inputs","derived_fields"):
        for target in LARGE_RELATIONS:
            key=CONTRACT[target]["pk"][0]
            bad(source,f"""
                WITH refs AS (
                    SELECT CASE WHEN json_valid(entity_key)
                       THEN json_extract_string(entity_key,'$.{key}') END AS target_key
                    FROM hard_data_{source} WHERE entity_table='{target}'
                      AND (CASE WHEN json_valid(entity_key) THEN json_extract(entity_key,'$."$scope"') IS NULL ELSE TRUE END)
                )
                SELECT 1 FROM refs r WHERE r.target_key IS NULL
                    OR NOT EXISTS(SELECT 1 FROM hard_data_{target} t WHERE t.{key}=r.target_key)
                LIMIT 1
            ""","unresolved canonical entity key")
    db.execute("DROP TABLE hard_data_context_ancestors")

def validate(tables):
    tables = complete_tables(tables)
    issues = []
    def fail(name, detail):
        issues.append(f"{name}: {detail}")
    for name, data in tables.items():
        if not data.schema.equals(SCHEMAS[name], check_metadata=False):
            fail(name, "incorrect columns, Arrow types, order or nullability")
            continue
        for fld in SCHEMAS[name]:
            if not fld.nullable and data[fld.name].null_count:
                fail(name, f"null in required field {fld.name}")
    if issues:
        raise ValidationError(issues)
    db = duckdb.connect(config={"memory_limit":"2GB","threads":2})
    try:
        for name, data in tables.items():
            db.register("hard_data_" + name, data)
        for name, spec in CONTRACT.items():
            for cols in [spec["pk"], *spec["unique"]]:
                cs = ", ".join(map(_q, cols))
                if db.execute(f"SELECT 1 FROM hard_data_{name} GROUP BY {cs} HAVING count(*)>1 LIMIT 1").fetchall():
                    fail(name, f"duplicate key {cols}")
            for fk in spec["fk"]:
                cols, target, tc = fk["columns"], fk["table"], fk["target_columns"]
                present = " AND ".join(f"a.{_q(c)} IS NOT NULL" for c in cols)
                join = " AND ".join(f"a.{_q(c)}=b.{_q(t)}" for c,t in zip(cols,tc))
                if db.execute(f"SELECT 1 FROM hard_data_{name} a WHERE {present} AND NOT EXISTS "
                              f"(SELECT 1 FROM hard_data_{target} b WHERE {join}) LIMIT 1").fetchall():
                    fail(name, f"unresolved FK {cols} -> {target}")
        if not issues:
            _check_large(db,fail,tables)
            validate_scopes(db, {n:"hard_data_"+n for n in TABLES}, SCHEMAS, fail)
    finally:
        db.close()
    if issues:
        raise ValidationError(issues)
    # Metadata relations are small and indexed by their actual canonical keys.
    # Large native signals/lexical observations never enter this validator.
    rows = {n: ([] if n in LARGE_RELATIONS else t.to_pylist()) for n,t in tables.items()}
    indices = {n:{tuple(r[c] for c in CONTRACT[n]["pk"]):r for r in rs}
               for n,rs in rows.items()}
    def get(t, *key):
        return indices[t].get(tuple(key), {})
    def check(name, condition, msg):
        if not condition:
            fail(name, msg)
    def agree(a,b):
        return a is None or b is None or a==b

    jsonfields = {
        "participants": ["attrs_json"], "participant_record_keys": ["attrs_json"],
        "person_links": ["from_scope","to_scope"],
        "field_definitions": ["levels_json"], "observation_units": ["native_record_key"],
        "outcomes": ["native_record_key"], "evidence_documents": ["payload"],
        "assertions": ["entity_key","hed_evidence","hed_answer","original_value"],
        "derivations": ["parameters"], "derivation_inputs": ["entity_key"],
        "derived_fields": ["entity_key"], "factor_levels": ["value","unit"],
        "release_coverage": ["scope"],
    }
    decoded = {}
    for name, cols in jsonfields.items():
        for r in rows[name]:
            for col in cols:
                v=r[col]
                if v is not None:
                    try: decoded[(name,tuple(r[c] for c in CONTRACT[name]["pk"]),col)] = json.loads(v)
                    except (ValueError,TypeError): fail(name,f"invalid JSON in {col}")
    def obj(t,r,col):
        return decoded.get((t,tuple(r[c] for c in CONTRACT[t]["pk"]),col))

    for r in rows["sources"]:
        check("sources",r["sha256"] is None or bool(re.fullmatch("[0-9a-fA-F]{64}",r["sha256"])),"invalid sha256")
    for r in rows["dataset_versions"]:
        src=get("sources",r["source_id"])
        check("dataset_versions",agree(src.get("dataset_id"),r["dataset_id"]),"source dataset mismatch")
        check("dataset_versions",bool(r["version"] or src.get("sha256") or src.get("revision")),"snapshot lacks version/hash/revision")
    for r in rows["dataset_aliases"]:
        check("dataset_aliases",agree(get("sources",r["source_id"]).get("dataset_id"),r["dataset_id"]),"source dataset mismatch")
    for name, keys, label in (("participants",("dataset_id",),"participant_id"),
                              ("sessions",("dataset_id","participant_id"),"session_id")):
        used=set()
        for r in rows[name]:
            key=tuple(r[k] for k in keys)+(r[label].casefold(),)
            check(name,key not in used,"BIDS label case collision")
            used.add(key)
    for r in rows["participants"]:
        check("participants",bool(re.fullmatch(r"sub-[A-Za-z0-9+]+",r["participant_id"])),"invalid BIDS participant_id")
        check("participants",r["age"] is None or math.isfinite(r["age"]) and r["age"]>=0,"invalid age")
        check("participants",r["sex"] in (None,"male","female","other"),"invalid canonical BIDS sex")
        check("participants",r["handedness"] in (None,"left","right","ambidextrous"),"invalid canonical BIDS handedness")
    for r in rows["sessions"]:
        check("sessions",bool(re.fullmatch(r"ses-[A-Za-z0-9+]+",r["session_id"])),"invalid BIDS session_id")
    for r in rows["participant_record_keys"]:
        record=get("participant_records",r["participant_record_id"])
        version=get("dataset_versions",r["dataset_version_id"])
        check("participant_record_keys",record["dataset_id"]==version["dataset_id"],"record/version dataset mismatch")
        check("participant_record_keys",agree(get("sources",r["source_id"]).get("dataset_id"),version["dataset_id"]),"source/version mismatch")
    for r in rows["person_links"]:
        check("person_links",isinstance(obj("person_links",r,"from_scope"),dict) and isinstance(obj("person_links",r,"to_scope"),dict),"endpoint qualifiers must be objects")
    def check_study_exp(name,r):
        if r.get("experiment_id"):
            check(name,agree(r.get("study_id"),get("experiments",r["experiment_id"]).get("study_id")),"experiment/study mismatch")
    for name in ("samples","measurements","tasks","factors","conditions"):
        for r in rows[name]: check_study_exp(name,r)
    for r in rows["samples"]:
        for c in ("n_enrolled","n_analysed"):
            check("samples",r[c] is None or r[c]>=0,"negative sample count")
        if r["parent_sample_id"]:
            check("samples",get("samples",r["parent_sample_id"])["study_id"]==r["study_id"],"parent sample study mismatch")
    for r in rows["sample_links"]:
        a=get("samples",r["from_sample_id"]); b=get("samples",r["to_sample_id"])
        n=r["overlap_n"]
        check("sample_links",r["from_sample_id"]!=r["to_sample_id"],"self-link")
        check("sample_links",n is None or n>=0,"negative overlap")
        if r["relation"]=="disjoint":
            check("sample_links",n in (None,0),"disjoint samples have positive overlap")
        if a.get("unit_of_analysis") and a["unit_of_analysis"]==b.get("unit_of_analysis"):
            check("sample_links",n is None or all(x.get("n_analysed") is None or n<=x["n_analysed"] for x in (a,b)),
                  "overlap exceeds analysed sample count")
    for r in rows["populations"]:
        if r["sample_id"]:
            check("populations",get("samples",r["sample_id"])["study_id"]==r["study_id"],"sample/study mismatch")
    for r in rows["measurements"]:
        ok=(r["measurement_kind"]=="acquired" and r["dataset_id"] is not None) or (r["measurement_kind"]=="analysis_definition" and r["study_id"] is not None)
        check("measurements",ok,"invalid acquired or study analysis definition scope")
    def ancestors(t,key,parent):
        seen=set()
        while key:
            if key in seen:
                fail(t,"cyclic parent relation")
                break
            seen.add(key)
            key=get(t,key).get(parent)
        return seen
    for r in rows["samples"]: ancestors("samples",r["sample_id"],"parent_sample_id")
    for r in rows["time_references"]:
        check("time_references",r["fs_hz"] is None or math.isfinite(r["fs_hz"]) and r["fs_hz"]>0,"invalid grid rate")
        if r["grid_kind"]=="regular":
            check("time_references",r["fs_hz"] is not None,"regular grid requires sampling rate")
        for key in ("time_scale","time_offset"):
            check("time_references",r[key] is None or math.isfinite(r[key]),"invalid clock transform")
        check("time_references",r["time_scale"] is None or r["time_scale"]>0,"invalid clock scale")
    for r in rows["factors"]:
        check("factors",r["design_role"] in (None,"within","between","both","unknown"),"invalid factor role")
        check("factors",r["variable_type"] in (None,"categorical","continuous","unknown"),"invalid variable type")
    used=set()
    for r in rows["condition_levels"]:
        level=get("factor_levels",r["level_id"]);f=get("factors",level["factor_id"]);c=get("conditions",r["condition_id"])
        check("condition_levels",f["study_id"]==c["study_id"] and agree(f["experiment_id"],c["experiment_id"]),"factor/condition scope mismatch")
        key=(r["condition_id"],f["factor_id"])
        if f["variable_type"]=="categorical":
            check("condition_levels",key not in used,"multiple categorical factor levels in one cell");used.add(key)
    def check_entity(name,r):
        t=r.get("entity_table");key=obj(name,r,"entity_key")
        try:
            scope=parse_scope(key)
        except (ValueError,TypeError) as exc:
            fail(name,f"invalid field scope: {exc}")
            return
        if scope is not None:
            if t in CONTRACT:
                check(name, not (set(scope)-set(SCHEMAS[t].names)), "unknown scope column")
                check(name,r.get("field_name") is None or r["field_name"] in SCHEMAS[t].names,"unknown entity field")
            return
        if t in CONTRACT:
            spec=CONTRACT[t]; pk=spec["pk"]
            valid_key=isinstance(key,dict) and set(key)==set(pk) and all(not isinstance(key[k],(dict,list)) for k in pk)
            check(name,valid_key and (t in LARGE_RELATIONS or tuple(key[k] for k in pk) in indices[t]),"unresolved canonical entity key")
            check(name,r.get("field_name") is None or r["field_name"] in SCHEMAS[t].names,"unknown entity field")
        # Native entities are validated by the domain adapter; preserve locator.
        elif t and not r.get("entity_key"):
            fail(name,"native entity lacks exact key")
    for name in ("assertions","derived_fields","derivation_inputs"):
        for r in rows[name]: check_entity(name,r)
    for r in rows["assertions"]:
        ev=obj("assertions",r,"hed_evidence");ans=obj("assertions",r,"hed_answer")
        try:
            validate_hed(ev,"evidence")
            if ans is not None:
                validate_hed(ans,"answer_one")
                check("assertions",ans["evidence"]==ev and ans["basis"]==r["basis"],"cached HED content differs")
            validate_hed(r["basis"] if r["basis"] is not None else "","basis")
        except Exception as e: fail("assertions",f"invalid HED fragment: {e.message if hasattr(e,'message') else e}")
        for item in ev if isinstance(ev,list) else []:
            if isinstance(item,dict):
                check("assertions",(r["evidence_document_id"],item.get("source")) in indices["evidence_sources"],"unresolved HED local source")
                check("assertions",bool(item.get("where") or r["locator_unavailable_reason"]),"missing source locator or reason")
        check("assertions",r["status"] in ("proposed","accepted","disputed","rejected"),"invalid assertion status")
    for r in rows["evidence_documents"]:
        check("evidence_documents",r["hed_schema_version"] in ("491a98115e3df65f1cdb12733fc75d819957eefe",),"unsupported native HED schema version")
        payload=obj("evidence_documents",r,"payload")
        if isinstance(payload,dict) and "template_version" in payload:
            try: validate_hed(payload)
            except Exception as e: fail("evidence_documents",f"invalid native HED model: {e}")
    # Specific corrections always have a before-value and source evidence;
    # the corrected value remains in the addressed canonical/native record.
    correction_claims = {(r["entity_table"],r["entity_key"],r["field_name"])
                         for r in rows["assertions"]
                         if r["method"]=="correction_evidence" and
                         r["status"]=="accepted" and r["original_value"] is not None}
    for r in rows["derived_fields"]:
        d=get("derivations",r["derivation_id"])
        if d["activity_type"]=="corrected":
            check("derived_fields", (r["entity_table"],r["entity_key"],r["field_name"])
                  in correction_claims,"correction lacks accepted original value and evidence")
    # Direct table writers must satisfy the same scientific checks as helpers.
    from .results import statistic, RESULT_LINK_RELATIONS
    for r in rows["results"]:
        sample=get("samples",r["sample_id"]); measurement=get("measurements",r["measurement_id"])
        check("results",agree(sample.get("study_id"),measurement.get("study_id")) and
              agree(sample.get("experiment_id"),measurement.get("experiment_id")),"sample/measurement scope mismatch")
        for key,relation in (("contrast_id","contrasts"),("condition_id","conditions")):
            if r[key]:
                target=get(relation,r[key])
                check("results",agree(target.get("study_id"),sample.get("study_id")) and
                      agree(target.get("experiment_id"),sample.get("experiment_id")),"target/sample scope mismatch")
                if key=="contrast_id":
                    check("results",agree(target.get("measurement_id"),r["measurement_id"]),"contrast measurement mismatch")
        check("results",r["observed_direction"] in (None,-1,0,1),"invalid direction")
        check("results",bool(r["result_source_id"] or r["derivation_id"]),"result lacks provenance")
        if r["result_source_id"]:
            check("results",bool(r["source_locator"] or r["locator_unavailable_reason"]),"missing source locator")
    for r in rows["result_statistics"]:
        q={k:v for k,v in r.items() if k not in ("statistic_id","result_id","statistic_type") and v is not None}
        try: statistic(r["statistic_type"],**q)
        except (ValueError,TypeError) as exc: fail("result_statistics",str(exc))
    # A cell sample can be the union analysis sample or a documented
    # subset (parent chain or explicit subset relation), not an unrelated group.
    parents=defaultdict(set)
    for r in rows["samples"]:
        if r["parent_sample_id"]: parents[r["sample_id"]].add(r["parent_sample_id"])
    for r in rows["sample_links"]:
        if r["relation"]=="subset_of": parents[r["from_sample_id"]].add(r["to_sample_id"])
    def sample_within(child,parent):
        seen=set(); pending=[child]
        while pending:
            sid=pending.pop()
            if sid==parent: return True
            if sid not in seen:
                seen.add(sid); pending.extend(parents[sid])
        return False
    for r in rows["condition_moments"]:
        result=get("results",r["result_id"]); sample=get("samples",r["sample_id"])
        parent=get("samples",result["sample_id"])
        check("condition_moments",sample_within(r["sample_id"],result["sample_id"]) and
              agree(sample.get("study_id"),parent.get("study_id")) and
              agree(sample.get("experiment_id"),parent.get("experiment_id")),"cell sample outside joint summary")
        check("condition_moments",result.get("result_type")=="condition_summary","not a joint condition summary")
        check("condition_moments",r["n"] is None or r["n"]>=0,"negative n")
        for k in ("mean","sd","exposure_time"):
            check("condition_moments",r[k] is None or math.isfinite(r[k]),"nonfinite cell moment")
        check("condition_moments",r["sd"] is None or r["sd"]>=0,"negative cell SD")
        check("condition_moments",r["event_count"] is None or r["event_count"]>=0,"negative event count")
        check("condition_moments",r["exposure_time"] is None or r["exposure_time"]>=0,"negative exposure time")
        if r["condition_id"]:
            c=get("conditions",r["condition_id"])
            check("condition_moments",agree(c.get("study_id"),sample.get("study_id")) and
                  agree(c.get("experiment_id"),sample.get("experiment_id")),"condition/sample scope mismatch")
    for r in rows["condition_covariances"]:
        a=get("condition_moments",r["moment_id_a"]); b=get("condition_moments",r["moment_id_b"])
        check("condition_covariances",agree(a.get("result_id"),b.get("result_id")),"moments not in same joint summary")
        check("condition_covariances",r["moment_id_a"]<=r["moment_id_b"],"noncanonical covariance endpoint order")
        check("condition_covariances",r["covariance_type"] in ("participant_cell","estimated_mean"),"unknown covariance type")
        check("condition_covariances",r["statistic_type"] in ("covariance","correlation"),"unknown covariance statistic")
        if r["covariance_type"]=="participant_cell" and r["n_pair"] is not None:
            check("condition_covariances",all(agree(r["count_unit"],x["count_unit"]) for x in (a,b)),
                  "paired count unit differs from cell count unit")
        check("condition_covariances",r["value"] is None or math.isfinite(r["value"]),"nonfinite covariance")
        check("condition_covariances",r["n_pair"] is None or r["n_pair"]>=0 and
              all(x.get("n") is None or r["n_pair"]<=x["n"] for x in (a,b)),"invalid paired count")
        if r["statistic_type"]=="correlation":
            check("condition_covariances",r["value"] is None or abs(r["value"])<=1,"invalid correlation")
        if r["moment_id_a"]==r["moment_id_b"] and r["value"] is not None:
            check("condition_covariances",r["value"]>=0 if r["statistic_type"]=="covariance" else r["value"]==1,
                  "invalid diagonal covariance/correlation")
    for r in rows["result_links"]:
        a=get("results",r["from_result_id"]); b=get("results",r["to_result_id"])
        check("result_links",r["from_result_id"]!=r["to_result_id"],"self-link")
        check("result_links",r["relation"] in RESULT_LINK_RELATIONS,"unknown relationship")
        if r["relation"]=="uses_moments":
            check("result_links",b["result_type"]=="condition_summary" and
                  a["measurement_id"]==b["measurement_id"] and a["sample_id"]==b["sample_id"],
                  "uses_moments must target a joint summary for the same measurement and analysis sample")
        if r["relation"] in ("correction","recalculation","synthesizes"):
            check("result_links",bool(a["derivation_id"] or a["result_source_id"]!=b["result_source_id"]),
                  "new result needs distinct source or derivation provenance")
    for r in rows["result_covariances"]:
        a=get("result_statistics",r["statistic_id_a"]); b=get("result_statistics",r["statistic_id_b"])
        check("result_covariances",r["statistic_id_a"]<=r["statistic_id_b"],"noncanonical covariance endpoint order")
        check("result_covariances",r["statistic_type"] in ("covariance","correlation"),"unknown covariance statistic")
        check("result_covariances",all(q["statistic_type"] in ("estimate","mean","median") and
              q["operator"] in (None,"eq") and q["value"] is not None for q in (a,b)),
              "covariance requires identified numerical estimates")
        check("result_covariances",r["value"] is None or math.isfinite(r["value"]),"nonfinite covariance")
        if r["statistic_type"]=="correlation":
            check("result_covariances",r["value"] is None or abs(r["value"])<=1,"invalid correlation")
        if r["statistic_id_a"]==r["statistic_id_b"] and r["value"] is not None:
            check("result_covariances",r["value"]>=0 if r["statistic_type"]=="covariance" else r["value"]==1,
                  "invalid diagonal covariance/correlation")
    for r in rows["release_coverage"]:
        check("release_coverage",r["table_name"] in SCHEMAS,"unknown common relation")
        check("release_coverage",r["availability"] in ("present","withheld","unavailable","not_collected","known_none"),"invalid coverage state")
    if issues:
        raise ValidationError(issues)
    return tables
