"""
Canonical Schema Normalizer for SQLite databases.

Extracts tables, columns (types, primary keys, nullability, inferred descriptions),
foreign-key relationships, and optional sample values into the project's canonical
schema dictionary format.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Dict, List, Optional


def _humanize_name(name: str) -> str:
    """Turn snake_case identifier into a concise human-readable description."""
    return name.replace("_", " ").strip().capitalize()


def extract_schema(db_path: str) -> Dict[str, Any]:
    """Connect to a SQLite database and extract its canonical schema dict."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database file not found: {db_path}")

    db_id = os.path.splitext(os.path.basename(db_path))[0]
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name;
        """
    )
    table_names = [row[0] for row in cur.fetchall()]

    tables: List[Dict[str, Any]] = []
    foreign_keys: List[Dict[str, str]] = []

    for tname in table_names:
        cur.execute(f'PRAGMA table_info("{tname}");')
        col_rows = cur.fetchall()
        columns: List[Dict[str, Any]] = []
        for cid, col_name, col_type, notnull, default_val, pk in col_rows:
            columns.append(
                {
                    "name": col_name,
                    "type": (col_type or "TEXT").upper(),
                    "primary_key": bool(pk),
                    "nullable": not bool(notnull) and not bool(pk),
                    "description": f"{_humanize_name(col_name)} in {tname}",
                }
            )

        tables.append(
            {
                "name": tname,
                "description": f"{_humanize_name(tname)} table",
                "columns": columns,
            }
        )

        cur.execute(f'PRAGMA foreign_key_list("{tname}");')
        fk_rows = cur.fetchall()
        for fk in fk_rows:
            # fk columns: (id, seq, table, from, to, on_update, on_delete, match)
            to_table = fk[2]
            from_col = fk[3]
            to_col = fk[4]
            if to_table and from_col and to_col:
                foreign_keys.append(
                    {
                        "from_table": tname,
                        "from_column": from_col,
                        "to_table": to_table,
                        "to_column": to_col,
                    }
                )

    conn.close()

    return {
        "db_id": db_id,
        "db_path": db_path,
        "tables": tables,
        "foreign_keys": foreign_keys,
    }


def get_sample_values(
    db_path: str, table: str, column: str, limit: int = 5
) -> List[Any]:
    """Retrieve up to `limit` distinct non-null sample values from table.column."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    try:
        cur.execute(
            f'SELECT DISTINCT "{column}" FROM "{table}" '
            f'WHERE "{column}" IS NOT NULL LIMIT ?;',
            (limit,),
        )
        return [row[0] for row in cur.fetchall()]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def get_column_values(db_path: str, table: str, column: str) -> List[Any]:
    """Retrieve all distinct non-null values from table.column."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    try:
        cur.execute(
            f'SELECT DISTINCT "{column}" FROM "{table}" '
            f'WHERE "{column}" IS NOT NULL;'
        )
        return [row[0] for row in cur.fetchall()]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def enrich_schema_with_samples(
    schema: Dict[str, Any], db_path: str, samples_per_column: int = 3
) -> Dict[str, Any]:
    """Attach `sample_values` to every column in the canonical schema."""
    import copy

    enriched = copy.deepcopy(schema)
    tables = enriched.get("tables", enriched.get("retrieved_tables", []))
    for tbl in tables:
        tname = tbl["name"]
        for col in tbl.get("columns", []):
            col["sample_values"] = get_sample_values(
                db_path, tname, col["name"], limit=samples_per_column
            )
    return enriched


def format_schema_for_prompt(
    schema: Dict[str, Any], tables: Optional[List[str]] = None
) -> str:
    """Format canonical or retrieved schema as SQLite CREATE TABLE statements."""
    schema_tables = schema.get("tables", schema.get("retrieved_tables", []))
    fks = schema.get("foreign_keys", schema.get("retrieved_foreign_keys", []))

    allowed = set(tables) if tables is not None else None
    ddl_blocks: List[str] = []

    for tbl in schema_tables:
        tname = tbl["name"]
        if allowed is not None and tname not in allowed:
            continue

        lines = []
        if tbl.get("description"):
            lines.append(f"-- Table {tname}: {tbl['description']}")
        lines.append(f"CREATE TABLE {tname} (")
        col_defs = []
        for col in tbl.get("columns", []):
            parts = [f"  {col['name']} {col.get('type', 'TEXT')}"]
            if col.get("primary_key"):
                parts.append("PRIMARY KEY")
            elif col.get("nullable") is False:
                parts.append("NOT NULL")
            comment_parts = []
            if col.get("description"):
                comment_parts.append(col["description"])
            if col.get("sample_values"):
                samples_str = ", ".join(repr(v) for v in col["sample_values"][:3])
                comment_parts.append(f"examples: {samples_str}")
            line = " ".join(parts)
            if comment_parts:
                line += f" -- {'; '.join(comment_parts)}"
            col_defs.append(line)

        table_fks = [fk for fk in fks if fk.get("from_table") == tname]
        for fk in table_fks:
            if allowed is None or fk.get("to_table") in allowed:
                col_defs.append(
                    f"  FOREIGN KEY ({fk['from_column']}) "
                    f"REFERENCES {fk['to_table']}({fk['to_column']})"
                )

        lines.append(",\n".join(col_defs))
        lines.append(");")
        ddl_blocks.append("\n".join(lines))

    return "\n\n".join(ddl_blocks)


def format_schema_for_display(schema: Dict[str, Any]) -> str:
    """Pretty-print canonical schema as Markdown for the UI Explorer."""
    db_id = schema.get("db_id", "unknown")
    tables = schema.get("tables", schema.get("retrieved_tables", []))
    fks = schema.get("foreign_keys", schema.get("retrieved_foreign_keys", []))

    lines = [f"# Database: `{db_id}` ({len(tables)} tables)\n"]
    for tbl in tables:
        lines.append(f"## 📋 `{tbl['name']}`")
        if tbl.get("description"):
            lines.append(f"*{tbl['description']}*\n")
        lines.append("| Column | Type | Key | Nullable | Sample Values |")
        lines.append("|--------|------|-----|----------|---------------|")
        for col in tbl.get("columns", []):
            key = "🔑 PK" if col.get("primary_key") else ""
            nullable = "Yes" if col.get("nullable", True) else "No"
            samples = ", ".join(str(v) for v in col.get("sample_values", [])[:3]) or "—"
            lines.append(
                f"| `{col['name']}` | `{col.get('type', 'TEXT')}` | {key} | {nullable} | {samples} |"
            )
        lines.append("")

    if fks:
        lines.append("## 🔗 Foreign Key Relationships")
        for fk in fks:
            lines.append(
                f"- `{fk['from_table']}.{fk['from_column']}` → `{fk['to_table']}.{fk['to_column']}`"
            )

    return "\n".join(lines)
