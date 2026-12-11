"""Authoritative physical schema."""
import hashlib
import json
from importlib.resources import files
import pyarrow as pa

SCHEMA_VERSION = "0.3.0"
CONTRACT = json.loads(files("hard_data").joinpath("data/contract.json").read_text())
TYPES = {
    "S": pa.string(), "L": pa.large_string(), "I": pa.int64(),
    "F": pa.float64(), "B": pa.bool_(), "T": pa.timestamp("us", tz="UTC"),
    "D": pa.date32(),
}
SCHEMAS = {name: pa.schema([pa.field(f["name"], TYPES[f["type"]],
                                     nullable=f["nullable"])
                           for f in spec["fields"]])
           for name, spec in CONTRACT.items()}
TABLES = tuple(SCHEMAS)
SCHEMA_FINGERPRINT = hashlib.sha256(json.dumps(
    CONTRACT, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def empty_table(name):
    return pa.Table.from_batches([], schema=SCHEMAS[name])

def table(name, rows):
    """Create a typed table from records; reject undeclared fields."""
    schema = SCHEMAS[name]
    rows = list(rows)
    if any(set(row) - set(schema.names) for row in rows):
        raise ValueError(f"{name}: undeclared column")
    return pa.Table.from_pylist(rows, schema=schema)

def complete_tables(tables):
    """Provide all canonical relations, preserving caller's exact physical types."""
    unknown = set(tables) - set(TABLES)
    if unknown:
        raise ValueError(f"Unknown relations: {sorted(unknown)}")
    return {name: tables[name] if name in tables else empty_table(name)
            for name in TABLES}

