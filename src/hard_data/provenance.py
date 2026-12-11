"""Field-level provenance using the common evidence and derivation relations.

A scope is a conjunction of equality predicates over the actual output
relation, not a query, a namespace or an inferred participant identity.
"""
from __future__ import annotations
import json
import math
from importlib.resources import files
from collections import defaultdict
import pyarrow as pa
from .native import HED_REVISION
from .sources import canonical_json, stable_id

PROVENANCE_CONTRACT = json.loads(files("hard_data").joinpath("data/provenance-contract.json").read_text())
SOURCE_ORIGINS = frozenset(PROVENANCE_CONTRACT["source_origins"])
ACTIVITY_TYPES = frozenset(PROVENANCE_CONTRACT["archive_activities"])
_MISSING = object()


def _scalar(value):
    return value is None or isinstance(value, (str, bool, int)) or (
        isinstance(value, float) and math.isfinite(value))


def scope_key(**columns):
    """Canonical field scope; no columns denotes the entire relation."""
    if any(not isinstance(k, str) or not k or not _scalar(v)
           for k, v in columns.items()):
        raise ValueError("Scope requires named columns and finite JSON scalar values")
    return canonical_json({"$scope": columns})


def parse_scope(key):
    """Return scope columns, or None for an exact (possibly native) key."""
    if isinstance(key, str):
        key = json.loads(key)
    if isinstance(key, dict) and "$scope" in key:
        if set(key) != {"$scope"} or not isinstance(key["$scope"], dict):
            raise ValueError("Invalid field scope")
        scope_key(**key["$scope"])
        return key["$scope"]
    return None


def _target(scope, key):
    if scope is not None and key is not None:
        raise ValueError("Supply either scope or exact key, not both")
    if key is not None:
        if not isinstance(key, dict) or not key or parse_scope(key) is not None or any(not _scalar(v) for v in key.values()):
            raise ValueError("Exact key requires a nonempty object without $scope")
        return canonical_json(key)
    return scope_key(**(scope if scope is not None else {}))


def _same_row(a, b):
    return {k:v for k,v in a.items() if v is not None} == {k:v for k,v in b.items() if v is not None}


def _append(rows, name, row, identity):
    # An adapter can pass a common dict of lists instead of holding a second
    # metadata model. Identical declarations are idempotent. For large archives
    # use ProvenanceBuilder, which indexes identities once.
    if isinstance(rows, ProvenanceBuilder):
        return rows.add(name, row, identity)
    old = next((r for r in rows.get(name, ()) if
                all(r.get(k) == row.get(k) for k in identity)), None)
    if old is not None:
        if not _same_row(old, row):
            raise ValueError(f"Conflicting {name} provenance declaration")
        return
    rows.setdefault(name, []).append(row)


class ProvenanceBuilder:
    """Index declaration identities while appending directly to adapter rows."""
    def __init__(self, rows):
        self.rows = rows
        self._indices = {}

    def add(self, name, row, identity):
        ident = tuple(identity)
        if (name, ident) not in self._indices:
            self._indices[name, ident] = {tuple(r.get(k) for k in ident): r
                                          for r in self.rows.get(name, ())}
        index = self._indices[name, ident]
        key = tuple(row.get(k) for k in ident)
        if key in index:
            if not _same_row(index[key], row):
                raise ValueError(f"Conflicting {name} provenance declaration")
            return
        index[key] = row
        self.rows.setdefault(name, []).append(row)


def declare_source_field(rows, *, entity_table, field_name, source_id, where,
                         origin, scope=None, key=None, quote="", basis="stated",
                         original_value=_MISSING):
    """Record source-backed origin once for a field/scope (or an exact row).

    'source_derived' describes processing by the original researchers, not the
    archive. 'source_unspecified' means the acquisition history is unresolved.
    Evidence must locate the actual field/procedure in its source. For a
    correction, retain the original value (including explicit JSON null if
    appropriate) and cite evidence; the corrected value is in the target row.
    """
    if origin not in SOURCE_ORIGINS:
        raise ValueError(f"Unknown source origin: {origin}")
    if not all(isinstance(v, str) and v for v in
               (entity_table, field_name, source_id, where)):
        raise ValueError("Target field, source ID and source location required")
    if origin == "correction_evidence":
        if key is None or original_value is _MISSING:
            raise ValueError("Correction evidence requires an exact key and original value")
    elif original_value is not _MISSING and key is None:
        raise ValueError("An original value must refer to an exact row")
    if origin in {"source_recorded", "source_reported", "source_derived",
                  "correction_evidence"} and basis not in {"stated", "inferred"}:
        raise ValueError("Known origin/correction requires stated or inferred evidence")
    target = _target(scope, key)
    document_id = stable_id("field-evidence", source_id)
    ev = [{"source": "source", "where": where, "quote": quote}]
    _append(rows, "evidence_documents", dict(
        evidence_document_id=document_id, source_id=source_id,
        hed_schema_version=HED_REVISION,
        payload=canonical_json({"source_id": source_id, "kind": "field_source_evidence"})),
        ("evidence_document_id",))
    _append(rows, "evidence_sources", dict(
        evidence_document_id=document_id, local_source_id="source", source_id=source_id),
        ("evidence_document_id", "local_source_id"))
    original = (None if original_value is _MISSING else
                canonical_json(original_value))
    assertion = dict(assertion_id=stable_id("field-assertion", entity_table,
                     field_name, target, source_id, ev, origin, basis, original),
                     entity_table=entity_table, entity_key=target,
                     field_name=field_name, evidence_document_id=document_id,
                     hed_evidence=canonical_json(ev), basis=basis,
                     original_value=original, method=origin, status="accepted")
    _append(rows, "assertions", assertion, ("assertion_id",))
    return assertion["assertion_id"]


def declare_derivation(rows, *, activity_type, entity_table, fields, inputs,
                        scope=None, key=None, software=None, software_version=None,
                        code_source_id=None, parameters=None):
    """Record one actual operation and its output fields; shared inputs dedupe.

    Inputs name pinned sources and optionally entity_table/entity_key, locator,
    selection. The same operation, parameters and inputs are shared across
    declarations on many output fields, not copied for each native row.
    """
    if activity_type not in ACTIVITY_TYPES:
        raise ValueError(f"Unknown field activity: {activity_type}")
    if activity_type == "corrected" and key is None:
        raise ValueError("Corrections require exact target keys")
    target = _target(scope, key)
    fields = [fields] if isinstance(fields, str) else list(fields)
    if not entity_table or not fields or any(not isinstance(x, str) or not x for x in fields):
        raise ValueError("Output table and fields required")
    inp = []
    for item in inputs:
        if set(item) - {"source_id", "entity_table", "entity_key", "locator", "selection"}:
            raise ValueError("Undeclared derivation input")
        if item.get("entity_key") is not None and not item.get("entity_table"):
            raise ValueError("An input entity key requires its relation")
        if not item.get("source_id"):
            raise ValueError("Derivation input source ID required")
        item = dict(item)
        for col in ("entity_key", "locator", "selection"):
            if col in item and item[col] is not None and not isinstance(item[col], str):
                item[col] = canonical_json(item[col])
        inp.append(item)
    if not inp:
        raise ValueError("At least one actual derivation input required")
    inp = [json.loads(s) for s in sorted({canonical_json(r) for r in inp})]
    params = canonical_json(parameters) if parameters is not None else None
    did = stable_id("field-derivation", activity_type, software, software_version,
                    code_source_id, params, inp)
    _append(rows, "derivations", dict(derivation_id=did, activity_type=activity_type,
            software=software, software_version=software_version,
            code_source_id=code_source_id, parameters=params), ("derivation_id",))
    for item in inp:
        row = dict(item, derivation_id=did, input_id=stable_id("field-input", did, item))
        _append(rows, "derivation_inputs", row, ("input_id",))
    for field in dict.fromkeys(fields):
        row = dict(derivation_id=did, entity_table=entity_table,
                   entity_key=target, field_name=field)
        _append(rows, "derived_fields", row,
                ("derivation_id", "entity_table", "entity_key", "field_name"))
    return did


def define_field(rows, *, dataset_id, entity_table, field_name, source_id,
                 long_name=None, description=None, units=None, levels=None,
                 term_url=None, source_file=None, evidence_tier=None):
    """Append an ordinary evidence-based dataset field definition."""
    row = dict(field_id=stable_id("field", dataset_id, entity_table, field_name,
                                 source_id), dataset_id=dataset_id,
               target_table=entity_table, field_name=field_name,
               source_id=source_id, long_name=long_name, description=description,
               units=units, levels_json=canonical_json(levels) if levels is not None else None,
               term_url=term_url, source_file=source_file, evidence_tier=evidence_tier)
    _append(rows, "field_definitions", row, ("field_id",))
    return row["field_id"]


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def validate_scopes(con, relations, schemas, fail):
    """Check concrete scope selectors against common/native relation schemas.

    Group matching by target and selector columns; even large datasets need
    one anti-join per selector shape rather than one scan per declaration.
    Native relations are checked once present in the release manifest.
    """
    specs = defaultdict(set)
    assertions = con.execute(f"SELECT entity_table,entity_key,field_name,method FROM {relations['assertions']}").fetchall()
    derived = con.execute(f"""SELECT f.entity_table,f.entity_key,f.field_name,d.activity_type
        FROM {relations['derived_fields']} f JOIN {relations['derivations']} d USING(derivation_id)""").fetchall()
    inputs = con.execute(f"""SELECT entity_table,entity_key,NULL,NULL
        FROM {relations['derivation_inputs']} WHERE entity_table IS NOT NULL""").fetchall()
    for origin, entries in (("assertions", assertions), ("derived_fields", derived),
                            ("derivation_inputs", inputs)):
        for target, raw, field, kind in entries:
            if target not in schemas or not raw:
                continue
            try:
                scope = parse_scope(raw)
                correction = kind in {"correction_evidence", "corrected"}
                exact = scope is None and (kind in SOURCE_ORIGINS or kind in ACTIVITY_TYPES)
                if scope is None and exact:
                    scope = json.loads(raw)
                if scope is None:
                    if (kind in SOURCE_ORIGINS or kind in ACTIVITY_TYPES) and field not in schemas[target].names:
                        fail(origin, f"{target}: unknown entity field {field}")
                    continue
                if correction and parse_scope(raw) is not None:
                    raise ValueError("Corrections require an exact row key")
                if not isinstance(scope, dict) or (exact and not scope) or any(not _scalar(v) for v in scope.values()):
                    raise ValueError("Invalid field scope/key")
                schema = schemas[target]
                if field is not None and field not in schema.names:
                    raise ValueError(f"unknown field {field}")
                if set(scope) - set(schema.names):
                    raise ValueError("unknown scope column")
                if scope:
                    columns = tuple(sorted(scope))
                    # JSON scalar selectors must represent the actual physical
                    # type; Arrow will reject incompatible values.
                    specs[target, columns, exact].add(canonical_json(scope))
            except (ValueError, TypeError) as exc:
                fail(origin, f"{target}: {exc}")
    for (target, cols, exact), selectors in specs.items():
        values = [json.loads(x) for x in sorted(selectors)]
        schema = schemas[target]
        registered=False
        try:
            selection = pa.Table.from_pylist(values, schema=pa.schema([schema.field(c) for c in cols]))
            con.register("_hard_data_scope_check", selection)
            registered=True
            qcols = [_q(c) for c in cols]
            join = " AND ".join(f"s.{c} IS NOT DISTINCT FROM t.{c}" for c in qcols)
            relation = relations[target]
            if exact:
                sql = f"""SELECT 1 FROM _hard_data_scope_check s
                    LEFT JOIN (SELECT {','.join(qcols)}, count(*) AS _hard_data_count
                    FROM {relation} GROUP BY {','.join(qcols)}) t ON {join}
                    WHERE coalesce(t._hard_data_count,0)<>1 LIMIT 1"""
            else:
                sql = f"""SELECT 1 FROM _hard_data_scope_check s WHERE NOT EXISTS
                    (SELECT 1 FROM {relation} t WHERE {join}) LIMIT 1"""
            if con.execute(sql).fetchall():
                fail("field_provenance", f"{target}: unresolved or nonunique {'correction key' if exact else 'field scope'} {cols}")
        except (ValueError, TypeError, pa.ArrowException) as exc:
            fail("field_provenance", f"{target}: invalid selector type: {exc}")
        finally:
            if registered: con.unregister("_hard_data_scope_check")


def register_field_provenance(con):
    """Expose a source/operation ledger without duplicating scientific rows.

    A field can have several source claims and several operations. Never
    silently collapse them into one winning label.
    """
    con.execute("""
        CREATE VIEW field_provenance AS
        SELECT a.entity_table AS target_table,a.field_name,a.entity_key,
               CAST(json_extract(a.entity_key,'$."$scope"') AS VARCHAR) AS field_scope,
               a.method AS category,e.source_id,
               a.hed_evidence AS evidence,a.original_value,a.basis,a.status,
               a.assertion_id,NULL::VARCHAR AS derivation_id,
               NULL::VARCHAR AS software,NULL::VARCHAR AS software_version,
               NULL::VARCHAR AS code_source_id,NULL::VARCHAR AS parameters,
               NULL::VARCHAR AS input_locator,NULL::VARCHAR AS input_selection
        FROM assertions a JOIN evidence_documents e USING(evidence_document_id)
        WHERE a.method IN ('source_recorded','source_reported','source_derived',
                           'source_unspecified','correction_evidence')
        UNION ALL
        SELECT f.entity_table,f.field_name,f.entity_key,
               CAST(json_extract(f.entity_key,'$."$scope"') AS VARCHAR),d.activity_type,i.source_id,
               NULL,NULL,NULL,NULL,NULL,d.derivation_id,d.software,
               d.software_version,d.code_source_id,d.parameters,i.locator,i.selection
        FROM derived_fields f JOIN derivations d USING(derivation_id)
        LEFT JOIN derivation_inputs i USING(derivation_id)
        WHERE d.activity_type IN ('harmonised','derived','corrected')
    """)


def require_native_scope_manifest(tables):
    """Prevent final readers from claiming scope validation without native files."""
    from .schema import SCHEMAS
    from .validation import ValidationError
    missing=set()
    activity={r["derivation_id"]:r["activity_type"] for r in tables["derivations"].to_pylist()}
    for name in ("assertions", "derived_fields", "derivation_inputs"):
        for r in tables[name].to_pylist():
            if r["entity_table"] not in SCHEMAS and r["entity_key"]:
                claim = r.get("method") in SOURCE_ORIGINS
                operation = name=="derived_fields" and activity.get(r.get("derivation_id")) in ACTIVITY_TYPES
                if claim or operation or parse_scope(r["entity_key"]) is not None:
                    missing.add(r["entity_table"])
    if missing:
        raise ValidationError([f"Scoped native fields require a native manifest: {sorted(missing)}"])
