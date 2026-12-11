"""Export Parquet or local HaRD relations to CSV using DuckDB."""
from pathlib import Path
import os
import tempfile

import duckdb
from .release import connect


def export_csv(source, output, *, table=None, sql=None):
    """Write a CSV with headers; refuse to replace an existing file."""
    source=Path(source).expanduser()
    output=Path(output).expanduser()
    if output.suffix.lower()!=".csv":
        raise ValueError("Output must be a .csv file")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"Output directory does not exist: {output.parent}")
    if source.is_dir():
        if (table is None)==(sql is None):
            raise ValueError("A HaRD bundle requires exactly one of --table or --sql")
        con=connect(source)
        try:
            if table is not None:
                tables={row[0] for row in con.execute("SHOW TABLES").fetchall()}
                if table not in tables:
                    raise ValueError(f"Unknown HaRD table: {table}")
                relation=con.table(table)
            else:
                statements=con.extract_statements(sql)
                if len(statements)!=1 or statements[0].type!=duckdb.StatementType.SELECT:
                    raise ValueError("--sql requires one SELECT query")
                relation=con.sql(sql)
            _write_csv(relation,output)
        finally:
            con.close()
    elif source.is_file():
        if source.suffix.lower()!=".parquet":
            raise ValueError("A standalone source must be a .parquet file")
        if table is not None or sql is not None:
            raise ValueError("--table and --sql are only for HaRD bundles")
        with duckdb.connect() as con:
            _write_csv(con.read_parquet(str(source)),output)
    else:
        raise FileNotFoundError(f"Source does not exist: {source}")
    return output


def _write_csv(relation, output):
    # Stage alongside the requested file. A hard link installs the completed
    # export without replacing even a file created concurrently.
    with tempfile.TemporaryDirectory(prefix=".hard-csv-",dir=output.parent) as temp:
        stage=Path(temp)/"export.csv"
        relation.write_csv(str(stage),header=True)
        os.link(stage,output)
