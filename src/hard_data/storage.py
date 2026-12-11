"""Bounded, typed Arrow and Parquet ingestion utilities."""
from pathlib import Path
import os
import tempfile
import pyarrow as pa
import pyarrow.parquet as pq
from .schema import SCHEMAS
from .sources import file_receipt

def align_table(name,data,*,allow_cast=False):
    """Project adapter data to one canonical physical table definition.

    Missing nullable columns become typed nulls. Extra fields are rejected.
    Conversion is explicit: no unit, identity or scientific meaning is inferred.
    """
    schema=SCHEMAS[name]
    if isinstance(data,pa.RecordBatch):
        data=pa.Table.from_batches([data])
    if set(data.column_names)-set(schema.names):
        raise ValueError(f"{name}: undeclared fields")
    arrays=[]
    for f in schema:
        if f.name not in data.column_names:
            if not f.nullable:
                raise ValueError(f"{name}: required field {f.name} missing")
            arr=pa.nulls(len(data),type=f.type)
        else:
            arr=data[f.name]
            if arr.type!=f.type:
                if not allow_cast:
                    raise ValueError(f"{name}.{f.name}: physical type differs")
                arr=arr.cast(f.type,safe=True)
            if not f.nullable and arr.null_count:
                raise ValueError(f"{name}.{f.name}: required field null")
        arrays.append(arr)
    return pa.Table.from_arrays(arrays,schema=schema)

def write_parquet_batches(path,batches,schema,*,compression="zstd"):
    """Write a new immutable Parquet file from bounded exact-schema batches.

    Returns a file receipt plus row count. Existing files are never replaced;
    no explicit cast, rescale or null coercion occurs.
    """
    path=Path(path)
    if path.exists(): raise FileExistsError(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temporary=tempfile.mkstemp(prefix=f".{path.name}-",suffix=".parquet",dir=path.parent)
    os.close(fd)
    total=0
    try:
        with pq.ParquetWriter(temporary,schema,compression=compression) as writer:
            for batch in batches:
                if not batch.schema.equals(schema,check_metadata=True):
                    raise ValueError("Ingestion batch does not have the declared Arrow schema")
                if isinstance(batch,pa.RecordBatch):
                    writer.write_batch(batch)
                elif isinstance(batch,pa.Table):
                    writer.write_table(batch)
                else:
                    raise TypeError("Expected Arrow Table or RecordBatch")
                total+=len(batch)
        pf=pq.ParquetFile(temporary)
        if not pf.schema_arrow.equals(schema,check_metadata=True) or pf.metadata.num_rows!=total:
            raise ValueError("Written Parquet schema or row count differs")
        os.link(temporary,path)  # atomic and refuses an existing destination
        return {**file_receipt(path),"rows":total}
    finally:
        Path(temporary).unlink(missing_ok=True)
