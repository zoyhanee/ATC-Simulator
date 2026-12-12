"""
Table writer: Parquet (zstd) when pyarrow is installed, otherwise
gzip-compressed JSON lines with the same columns.
"""

from __future__ import annotations

import gzip
import json
import os
from typing import Any


def parquet_available() -> bool:
    try:
        import pyarrow  # noqa: F401
        import pyarrow.parquet  # noqa: F401
    except ImportError:
        return False
    return True


def _arrow_schema(schema: list[tuple[str, str]]):
    import pyarrow as pa

    types = {
        "string": pa.string(), "float": pa.float64(), "int": pa.int64(), "bool": pa.bool_(),
        "list_float": pa.list_(pa.float64()), "list_bool": pa.list_(pa.bool_()),
    }
    return pa.schema([(name, types[kind]) for name, kind in schema])


def write_table(
    rows: list[dict[str, Any]],
    path: str,
    schema: list[tuple[str, str]],
    fmt: str = "auto",
) -> str | None:
    """
    Write rows to `path` + ".parquet" (or ".jsonl.gz"). Returns the file
    written, or None when there are no rows. fmt: auto / parquet / jsonl.
    """

    if not rows:
        return None
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if fmt == "parquet" or (fmt == "auto" and parquet_available()):
        import pyarrow as pa
        import pyarrow.parquet as pq

        table = pa.Table.from_pylist(rows, schema=_arrow_schema(schema))
        target = path + ".parquet"
        pq.write_table(table, target, compression="zstd")
        return target
    target = path + ".jsonl.gz"
    columns = [name for name, _ in schema]
    with gzip.open(target, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps({c: row.get(c) for c in columns}, ensure_ascii=False))
            handle.write("\n")
    return target


def read_table(path: str) -> list[dict[str, Any]]:
    """Read back a table written by write_table (tests, small checks)."""
    if path.endswith(".parquet"):
        import pyarrow.parquet as pq

        return pq.read_table(path).to_pylist()
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
