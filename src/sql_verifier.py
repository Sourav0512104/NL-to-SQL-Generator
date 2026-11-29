"""
7-Layer Deterministic SQL Verifier for Noise-Aware Text-to-SQL.

Layers:
    1. Parsing          – syntax check via sqlglot
    2. Safety           – only SELECT; reject DDL/DML, multi-statement, dangerous patterns
    3. Identifiers      – every table / column maps to the true schema
    4. Relationships    – JOIN conditions compared against declared FKs
    5. Values           – string literals checked against actual DB column values
    6. Execution        – run the query (read-only, with timeout)
    7. Query Plan       – EXPLAIN QUERY PLAN diagnostics

Public entry point
------------------
>>> verifier = SQLVerifier()
>>> result = verifier.verify(sql, true_schema, db_path)
"""

from __future__ import annotations

import re
import sqlite3
import textwrap
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

import sqlglot
import sqlglot.expressions as exp
import sqlparse

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DANGEROUS_KEYWORDS = re.compile(
    r"\b(ATTACH|DETACH|LOAD_EXTENSION|PRAGMA\s+(?!table_info|database_list))"
    r"|RANDOMBLOB|WRITEFILE|FTS3_TOKENIZER",
    re.IGNORECASE,
)

_MUTATING_TYPES = tuple(
    t for t in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Create", None),
        getattr(exp, "Alter", None),
        getattr(exp, "AlterTable", None),
        getattr(exp, "Command", None),
    ) if t is not None
)

_EXEC_TIMEOUT_SECONDS = 10
_EXEC_ROW_LIMIT = 50
_FUZZY_MATCH_THRESHOLD = 0.80          # SequenceMatcher ratio
_LARGE_TABLE_SCAN_THRESHOLD = 10_000   # rows – flag full scans above this

# ---------------------------------------------------------------------------
# Helper: build schema lookup structures
# ---------------------------------------------------------------------------

def _build_schema_lookup(
    true_schema: dict,
) -> Tuple[
    Dict[str, str],              # lower_table -> canonical_table
    Dict[str, Dict[str, str]],   # lower_table -> {lower_col: canonical_col}
    Set[str],                    # all canonical columns (lower) across all tables
    List[dict],                  # FK list from schema
]:
    """Pre-compute case-insensitive lookups for fast identifier validation."""
    table_map: Dict[str, str] = {}
    column_map: Dict[str, Dict[str, str]] = {}
    all_columns: Set[str] = set()
    fks: List[dict] = true_schema.get("foreign_keys", [])

    for tbl in true_schema.get("tables", []):
        tname = tbl["name"]
        tname_lower = tname.lower()
        table_map[tname_lower] = tname
        col_sub: Dict[str, str] = {}
        for col in tbl.get("columns", []):
            cname = col["name"]
            cname_lower = cname.lower()
            col_sub[cname_lower] = cname
            all_columns.add(cname_lower)
        column_map[tname_lower] = col_sub

    return table_map, column_map, all_columns, fks


def _levenshtein_ratio(a: str, b: str) -> float:
    """Return SequenceMatcher ratio (0-1) between two strings."""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ---------------------------------------------------------------------------
# SQLVerifier
# ---------------------------------------------------------------------------

class SQLVerifier:
    """Deterministic 7-layer SQL verifier."""

    def __init__(self, dialect: str = "sqlite"):
        self.dialect = dialect

    # ------------------------------------------------------------------ #
    #  Public API                                                         #
    # ------------------------------------------------------------------ #

    def verify(
        self,
        sql: str,
        true_schema: dict,
        db_path: str | None = None,
    ) -> dict:
        """Run all 7 verification layers and return a comprehensive report.

        Parameters
        ----------
        sql : str
            The SQL query string to verify.
        true_schema : dict
            Canonical schema dict (see project interface spec).
        db_path : str, optional
            Path to the SQLite database file (needed for layers 5-7).

        Returns
        -------
        dict  – matching the ``sql_verifier`` interface specification.
        """
        layers: Dict[str, dict] = {}

        # --- Layer 1: Parsing ---
        layer1 = self._check_parsing(sql)
        layers["parsing"] = layer1

        # If parsing fails hard, short-circuit remaining AST-dependent layers.
        can_ast = layer1["status"] == "PASS"

        # --- Layer 2: Safety ---
        layers["safety"] = self._check_safety(sql, can_ast)

        # --- Layer 3: Identifiers ---
        layers["identifiers"] = (
            self._check_identifiers(sql, true_schema)
            if can_ast
            else {"status": "FAIL", "details": "Skipped – SQL did not parse.", "invalid": []}
        )

        # --- Layer 4: Relationships ---
        layers["relationships"] = (
            self._check_relationships(sql, true_schema)
            if can_ast
            else {"status": "FLAG", "details": "Skipped – SQL did not parse."}
        )

        # --- Layer 5: Values ---
        layers["values"] = (
            self._check_values(sql, true_schema, db_path)
            if can_ast
            else {"status": "FLAG", "details": "Skipped – SQL did not parse."}
        )

        # --- Layer 6: Execution ---
        layers["execution"] = self._check_execution(sql, db_path)

        # --- Layer 7: Query Plan ---
        layers["query_plan"] = self._check_query_plan(sql, db_path)

        # ---- Roll-up overall status ----
        overall = self._roll_up(layers)
        error_summary = self._error_summary(layers)

        return {
            "overall_status": overall,
            "layers": layers,
            "error_summary": error_summary,
        }

    # ------------------------------------------------------------------ #
    #  Layer 1 – Parsing                                                  #
    # ------------------------------------------------------------------ #

    def _check_parsing(self, sql: str) -> dict:
        """Parse *sql* with sqlglot and report syntax issues."""
        if not sql or not sql.strip():
            return {
                "status": "FAIL",
                "details": "Empty SQL string.",
            }
        try:
            trees = sqlglot.parse(sql, read=self.dialect, error_level=sqlglot.ErrorLevel.RAISE)
            if not trees or trees[0] is None:
                return {
                    "status": "FAIL",
                    "details": "sqlglot returned no AST.",
                }
            return {
                "status": "PASS",
                "details": f"Parsed successfully ({len(trees)} statement(s)).",
                "statement_count": len(trees),
            }
        except sqlglot.errors.ParseError as exc:
            return {
                "status": "FAIL",
                "details": f"Parse error: {exc}",
            }
        except Exception as exc:  # pragma: no cover – defensive
            return {
                "status": "FAIL",
                "details": f"Unexpected parse error: {exc}",
            }

    # ------------------------------------------------------------------ #
    #  Layer 2 – Safety                                                   #
    # ------------------------------------------------------------------ #

    def _check_safety(self, sql: str, can_ast: bool) -> dict:
        """Reject anything that is not a pure read-only SELECT."""
        issues: List[str] = []

        # --- Multi-statement check (simple semicolon heuristic) ---
        stmts = [s.strip() for s in sqlparse.split(sql) if s.strip()]
        if len(stmts) > 1:
            issues.append(f"Multiple statements detected ({len(stmts)}).")

        # --- AST-based type check ---
        if can_ast:
            try:
                trees = sqlglot.parse(sql, read=self.dialect)
                for tree in trees:
                    if tree is None:
                        continue
                    # Top-level type
                    if isinstance(tree, _MUTATING_TYPES):
                        issues.append(
                            f"Non-SELECT statement: {type(tree).__name__}."
                        )
                    # Look for nested mutating sub-expressions
                    for node in tree.walk():
                        if isinstance(node, _MUTATING_TYPES):
                            issues.append(
                                f"Nested mutating statement: {type(node).__name__}."
                            )
                            break  # one is enough
            except Exception:
                pass  # parsing errors handled in Layer 1

        # --- Keyword / regex check (defence-in-depth) ---
        if _DANGEROUS_KEYWORDS.search(sql):
            issues.append("Dangerous keyword / function detected.")

        if issues:
            return {"status": "FAIL", "details": "; ".join(issues)}
        return {"status": "PASS", "details": "Read-only SELECT statement."}

    # ------------------------------------------------------------------ #
    #  Layer 3 – Identifier Validation                                    #
    # ------------------------------------------------------------------ #

    def _check_identifiers(self, sql: str, true_schema: dict) -> dict:
        """Validate every table and column reference against *true_schema*."""
        table_map, column_map, all_columns, _ = _build_schema_lookup(true_schema)

        # --- Extract references ---
        ref_tables = self._extract_table_references(sql)
        ref_columns = self._extract_column_references(sql)

        # Build alias -> real_table mapping
        alias_map = self._extract_alias_map(sql)  # alias_lower -> table_lower

        invalid: List[dict] = []
        valid_tables: List[str] = []
        valid_columns: List[str] = []

        # Validate tables
        for tbl in ref_tables:
            tbl_lower = tbl.lower()
            if tbl_lower in table_map:
                valid_tables.append(tbl)
            elif tbl_lower in alias_map:
                # It's an alias – skip (actual table already captured)
                pass
            else:
                invalid.append({"type": "table", "name": tbl, "reason": "not_in_schema"})

        # Determine which tables are referenced (resolved through aliases)
        resolved_tables: Set[str] = set()
        for tbl in ref_tables:
            tbl_lower = tbl.lower()
            if tbl_lower in table_map:
                resolved_tables.add(tbl_lower)
        for alias_lower, real_lower in alias_map.items():
            if real_lower in table_map:
                resolved_tables.add(real_lower)

        # Validate columns
        for qual_table, col_name in ref_columns:
            col_lower = col_name.lower()
            if col_lower == "*":
                continue  # wildcard – always OK

            if qual_table:
                # Qualified reference (table.column or alias.column)
                qual_lower = qual_table.lower()
                # Resolve through alias
                real_table = alias_map.get(qual_lower, qual_lower)
                if real_table in column_map:
                    if col_lower not in column_map[real_table]:
                        invalid.append({
                            "type": "column",
                            "name": f"{qual_table}.{col_name}",
                            "table": real_table,
                            "reason": "column_not_in_table",
                        })
                    else:
                        valid_columns.append(f"{qual_table}.{col_name}")
                elif real_table in table_map:
                    # table exists, resolve again
                    if col_lower not in column_map.get(real_table, {}):
                        invalid.append({
                            "type": "column",
                            "name": f"{qual_table}.{col_name}",
                            "table": real_table,
                            "reason": "column_not_in_table",
                        })
                    else:
                        valid_columns.append(f"{qual_table}.{col_name}")
                else:
                    # Qualifier is not a known table or alias – already flagged
                    invalid.append({
                        "type": "column",
                        "name": f"{qual_table}.{col_name}",
                        "table": qual_lower,
                        "reason": "unknown_qualifier",
                    })
            else:
                # Unqualified column – must exist in at least one referenced table
                found = False
                # First check only referenced tables
                for rt in resolved_tables:
                    if col_lower in column_map.get(rt, {}):
                        found = True
                        break
                # Fallback: check all schema tables
                if not found and col_lower in all_columns:
                    found = True
                if not found:
                    invalid.append({
                        "type": "column",
                        "name": col_name,
                        "reason": "not_in_any_table",
                    })
                else:
                    valid_columns.append(col_name)

        status = "FAIL" if invalid else "PASS"
        details = (
            f"All identifiers valid ({len(valid_tables)} tables, {len(valid_columns)} columns)."
            if not invalid
            else f"{len(invalid)} invalid identifier(s) found."
        )

        return {
            "status": status,
            "details": details,
            "invalid": invalid,
            "valid_tables": valid_tables,
            "valid_columns": valid_columns,
        }

    # ------------------------------------------------------------------ #
    #  Layer 4 – Relationship / Join Checks                               #
    # ------------------------------------------------------------------ #

    def _check_relationships(self, sql: str, true_schema: dict) -> dict:
        """Check whether JOIN conditions match declared foreign keys."""
        _, _, _, fks = _build_schema_lookup(true_schema)
        alias_map = self._extract_alias_map(sql)

        join_conds = self._extract_join_conditions(sql)
        if not join_conds:
            return {
                "status": "PASS",
                "details": "No JOINs found – nothing to check.",
                "joins_checked": 0,
            }

        # Build a set of normalised FK pairs for fast lookup
        fk_set: Set[Tuple[str, str, str, str]] = set()
        for fk in fks:
            ft = fk["from_table"].lower()
            fc = fk["from_column"].lower()
            tt = fk["to_table"].lower()
            tc = fk["to_column"].lower()
            fk_set.add((ft, fc, tt, tc))
            fk_set.add((tt, tc, ft, fc))  # bidirectional lookup

        matched: List[dict] = []
        unmatched: List[dict] = []

        for jc in join_conds:
            left_table = self._resolve_alias(jc.get("left_table", ""), alias_map).lower()
            left_col = jc.get("left_column", "").lower()
            right_table = self._resolve_alias(jc.get("right_table", ""), alias_map).lower()
            right_col = jc.get("right_column", "").lower()

            if (left_table, left_col, right_table, right_col) in fk_set:
                matched.append(jc)
            else:
                unmatched.append(jc)

        status = "PASS" if not unmatched else "FLAG"
        details_parts: List[str] = []
        if matched:
            details_parts.append(f"{len(matched)} join(s) match FK constraints.")
        if unmatched:
            details_parts.append(
                f"{len(unmatched)} join(s) do not match any declared FK "
                "(may still be valid)."
            )
        return {
            "status": status,
            "details": " ".join(details_parts),
            "joins_checked": len(join_conds),
            "matched_fk": matched,
            "unmatched_fk": unmatched,
        }

    # ------------------------------------------------------------------ #
    #  Layer 5 – Value / Literal Checks                                   #
    # ------------------------------------------------------------------ #

    def _check_values(
        self, sql: str, true_schema: dict, db_path: str | None
    ) -> dict:
        """Check string literals against actual column values in the DB."""
        literals = self._extract_string_literals(sql)
        if not literals:
            return {
                "status": "PASS",
                "details": "No string literals to check.",
                "literals_checked": 0,
            }

        if not db_path:
            return {
                "status": "FLAG",
                "details": f"{len(literals)} literal(s) found but no db_path provided; cannot verify.",
                "literals_checked": 0,
                "literals": literals,
            }

        table_map, column_map, _, _ = _build_schema_lookup(true_schema)
        alias_map = self._extract_alias_map(sql)

        grounded: List[dict] = []
        ungrounded: List[dict] = []
        near_misses: List[dict] = []

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        except Exception:
            try:
                conn = sqlite3.connect(db_path, timeout=5)
            except Exception as exc:
                return {
                    "status": "FLAG",
                    "details": f"Cannot connect to database for value checking: {exc}",
                    "literals_checked": 0,
                }

        try:
            for lit in literals:
                value = lit.get("value", "")
                qual_table = lit.get("table", "")
                col_name = lit.get("column", "")

                # Resolve alias
                real_table = self._resolve_alias(qual_table, alias_map).lower() if qual_table else ""

                # If we know the table and column, do a targeted check
                if real_table and real_table in table_map and col_name:
                    canonical_table = table_map[real_table]
                    result = self._value_exists_in_column(
                        conn, canonical_table, col_name, value
                    )
                    entry = {
                        "value": value,
                        "table": canonical_table,
                        "column": col_name,
                        **result,
                    }
                    if result["exact_match"]:
                        grounded.append(entry)
                    elif result.get("near_match"):
                        near_misses.append(entry)
                    else:
                        ungrounded.append(entry)
                else:
                    # Unqualified – try every referenced table's text columns
                    found = False
                    near = False
                    for tbl_lower in table_map:
                        cols = column_map.get(tbl_lower, {})
                        # Try the specific column if known
                        targets = [col_name] if col_name else list(cols.keys())
                        for c in targets:
                            result = self._value_exists_in_column(
                                conn, table_map[tbl_lower], c, value
                            )
                            if result["exact_match"]:
                                grounded.append({
                                    "value": value,
                                    "table": table_map[tbl_lower],
                                    "column": c,
                                    **result,
                                })
                                found = True
                                break
                            if result.get("near_match"):
                                near_misses.append({
                                    "value": value,
                                    "table": table_map[tbl_lower],
                                    "column": c,
                                    **result,
                                })
                                near = True
                        if found:
                            break
                    if not found and not near:
                        ungrounded.append({"value": value, "table": qual_table, "column": col_name})
        finally:
            conn.close()

        status = "PASS" if not ungrounded and not near_misses else "FLAG"
        parts: List[str] = []
        if grounded:
            parts.append(f"{len(grounded)} grounded")
        if near_misses:
            parts.append(f"{len(near_misses)} near-miss(es)")
        if ungrounded:
            parts.append(f"{len(ungrounded)} ungrounded")
        details = f"Checked {len(literals)} literal(s): " + ", ".join(parts) + "."

        return {
            "status": status,
            "details": details,
            "literals_checked": len(literals),
            "grounded": grounded,
            "near_misses": near_misses,
            "ungrounded": ungrounded,
        }

    # ------------------------------------------------------------------ #
    #  Layer 6 – Execution                                                #
    # ------------------------------------------------------------------ #

    def _check_execution(self, sql: str, db_path: str | None) -> dict:
        """Execute the SQL (read-only) and return result metadata."""
        if not db_path:
            return {
                "status": "FLAG",
                "details": "No db_path provided; execution skipped.",
                "result": None,
                "row_count": None,
            }

        try:
            conn = sqlite3.connect(
                f"file:{db_path}?mode=ro",
                uri=True,
                timeout=_EXEC_TIMEOUT_SECONDS,
            )
        except Exception:
            try:
                conn = sqlite3.connect(db_path, timeout=_EXEC_TIMEOUT_SECONDS)
            except Exception as exc:
                return {
                    "status": "FAIL",
                    "details": f"Cannot connect to database: {exc}",
                    "result": None,
                    "row_count": None,
                }

        try:
            cursor = conn.cursor()
            cursor.execute(sql)
            columns = (
                [desc[0] for desc in cursor.description] if cursor.description else []
            )
            rows = cursor.fetchmany(_EXEC_ROW_LIMIT)
            # Attempt to count total rows without re-executing
            remaining = cursor.fetchall()
            total_rows = len(rows) + len(remaining)

            return {
                "status": "PASS",
                "details": f"Executed successfully. {total_rows} row(s) returned.",
                "result": {
                    "columns": columns,
                    "sample_rows": [list(r) for r in rows[:10]],
                },
                "row_count": total_rows,
            }
        except Exception as exc:
            return {
                "status": "FAIL",
                "details": f"Execution error: {exc}",
                "result": None,
                "row_count": None,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------ #
    #  Layer 7 – Query Plan Inspection                                    #
    # ------------------------------------------------------------------ #

    def _check_query_plan(self, sql: str, db_path: str | None) -> dict:
        """Run ``EXPLAIN QUERY PLAN`` and flag potential issues."""
        if not db_path:
            return {
                "status": "FLAG",
                "details": "No db_path provided; query plan analysis skipped.",
            }

        try:
            conn = sqlite3.connect(
                f"file:{db_path}?mode=ro",
                uri=True,
                timeout=_EXEC_TIMEOUT_SECONDS,
            )
        except Exception:
            try:
                conn = sqlite3.connect(db_path, timeout=_EXEC_TIMEOUT_SECONDS)
            except Exception as exc:
                return {
                    "status": "FLAG",
                    "details": f"Cannot connect for query plan: {exc}",
                }

        try:
            cursor = conn.cursor()
            cursor.execute(f"EXPLAIN QUERY PLAN {sql}")
            plan_rows = cursor.fetchall()

            warnings: List[str] = []
            plan_lines: List[str] = []
            for row in plan_rows:
                detail = str(row[-1]) if row else ""
                plan_lines.append(detail)
                # Flag full table scans
                if "SCAN TABLE" in detail.upper() or "SCAN" in detail.upper():
                    table_match = re.search(r"SCAN\s+TABLE\s+(\w+)", detail, re.IGNORECASE)
                    if table_match:
                        tname = table_match.group(1)
                        row_count = self._table_row_count(conn, tname)
                        if row_count is not None and row_count > _LARGE_TABLE_SCAN_THRESHOLD:
                            warnings.append(
                                f"Full table scan on '{tname}' ({row_count:,} rows)."
                            )

            status = "FLAG" if warnings else "PASS"
            details_parts = []
            if warnings:
                details_parts.append("Potential issues: " + "; ".join(warnings))
            else:
                details_parts.append("No concerning patterns found.")
            return {
                "status": status,
                "details": " ".join(details_parts),
                "plan": plan_lines,
                "warnings": warnings,
            }
        except Exception as exc:
            return {
                "status": "FLAG",
                "details": f"Query plan analysis error: {exc}",
            }
        finally:
            conn.close()

    # ================================================================== #
    #  Utility / extraction helpers                                       #
    # ================================================================== #

    # ---- Table references ------------------------------------------------

    def _extract_table_references(self, sql: str) -> List[str]:
        """Return every table name referenced in *sql* (deduplicated, order-preserving)."""
        tables: List[str] = []
        seen: Set[str] = set()
        try:
            for tree in sqlglot.parse(sql, read=self.dialect):
                if tree is None:
                    continue
                for node in tree.walk():
                    if isinstance(node, exp.Table):
                        name = node.name
                        if name and name.lower() not in seen:
                            seen.add(name.lower())
                            tables.append(name)
        except Exception:
            pass
        return tables

    # ---- Column references -----------------------------------------------

    def _extract_column_references(self, sql: str) -> List[Tuple[Optional[str], str]]:
        """Return ``(qualifier_or_None, column_name)`` for every column reference."""
        columns: List[Tuple[Optional[str], str]] = []
        seen: Set[Tuple[str, str]] = set()
        try:
            for tree in sqlglot.parse(sql, read=self.dialect):
                if tree is None:
                    continue
                for node in tree.walk():
                    if isinstance(node, exp.Column):
                        col_name = node.name
                        table_ref = node.table if node.table else None
                        key = (table_ref or "", col_name)
                        if key not in seen:
                            seen.add(key)
                            columns.append((table_ref, col_name))
                    elif isinstance(node, exp.Star):
                        table_ref = node.args.get("table")
                        tname = table_ref.name if table_ref else None
                        key = (tname or "", "*")
                        if key not in seen:
                            seen.add(key)
                            columns.append((tname, "*"))
        except Exception:
            pass
        return columns

    # ---- Alias map -------------------------------------------------------

    def _extract_alias_map(self, sql: str) -> Dict[str, str]:
        """Return ``{alias_lower: real_table_lower}`` for all table aliases."""
        aliases: Dict[str, str] = {}
        try:
            for tree in sqlglot.parse(sql, read=self.dialect):
                if tree is None:
                    continue
                for node in tree.walk():
                    if isinstance(node, exp.Table):
                        alias = node.alias
                        if alias:
                            aliases[alias.lower()] = node.name.lower()
        except Exception:
            pass
        return aliases

    # ---- String literals -------------------------------------------------

    def _extract_string_literals(self, sql: str) -> List[dict]:
        """Extract string literals paired with their comparison column when possible.

        Returns a list of dicts: ``{"value": ..., "table": ..., "column": ...}``.
        """
        literals: List[dict] = []
        try:
            for tree in sqlglot.parse(sql, read=self.dialect):
                if tree is None:
                    continue
                for node in tree.walk():
                    # Match EQ, NEQ, Like, ILike, In, etc.
                    if isinstance(node, (exp.EQ, exp.NEQ, exp.Like, exp.ILike,
                                         exp.Is, exp.GT, exp.GTE, exp.LT, exp.LTE)):
                        col_info = self._col_and_literal_from_binary(node)
                        if col_info:
                            literals.append(col_info)
                    elif isinstance(node, exp.In):
                        # IN ('a','b',...)
                        col_node = node.this
                        table_ref = None
                        col_name = None
                        if isinstance(col_node, exp.Column):
                            col_name = col_node.name
                            table_ref = col_node.table if col_node.table else None
                        for child in node.expressions:
                            if isinstance(child, exp.Literal) and child.is_string:
                                literals.append({
                                    "value": child.this,
                                    "table": table_ref or "",
                                    "column": col_name or "",
                                })
                    elif isinstance(node, exp.Between):
                        col_node = node.this
                        table_ref = None
                        col_name = None
                        if isinstance(col_node, exp.Column):
                            col_name = col_node.name
                            table_ref = col_node.table if col_node.table else None
                        for bound in [node.args.get("low"), node.args.get("high")]:
                            if isinstance(bound, exp.Literal) and bound.is_string:
                                literals.append({
                                    "value": bound.this,
                                    "table": table_ref or "",
                                    "column": col_name or "",
                                })
        except Exception:
            pass
        return literals

    @staticmethod
    def _col_and_literal_from_binary(node: exp.Binary) -> Optional[dict]:
        """Given a binary comparison, extract the column side and the literal side."""
        left, right = node.left, node.right
        col_node: Optional[exp.Column] = None
        lit_node: Optional[exp.Literal] = None

        if isinstance(left, exp.Column) and isinstance(right, exp.Literal) and right.is_string:
            col_node, lit_node = left, right
        elif isinstance(right, exp.Column) and isinstance(left, exp.Literal) and left.is_string:
            col_node, lit_node = right, left
        else:
            return None

        table_ref = col_node.table if col_node.table else ""
        return {
            "value": lit_node.this,
            "table": table_ref,
            "column": col_node.name,
        }

    # ---- JOIN conditions -------------------------------------------------

    def _extract_join_conditions(self, sql: str) -> List[dict]:
        """Extract ``{left_table, left_column, right_table, right_column}`` from JOINs."""
        conditions: List[dict] = []
        try:
            for tree in sqlglot.parse(sql, read=self.dialect):
                if tree is None:
                    continue
                for node in tree.walk():
                    if isinstance(node, exp.Join):
                        on_clause = node.args.get("on")
                        if on_clause is None:
                            continue
                        # Walk the ON clause for EQ nodes
                        for eq_node in on_clause.walk():
                            if isinstance(eq_node, exp.EQ):
                                left_col = eq_node.left
                                right_col = eq_node.right
                                if isinstance(left_col, exp.Column) and isinstance(right_col, exp.Column):
                                    conditions.append({
                                        "left_table": left_col.table or "",
                                        "left_column": left_col.name,
                                        "right_table": right_col.table or "",
                                        "right_column": right_col.name,
                                    })
        except Exception:
            pass
        return conditions

    # ---- Value checking helpers ------------------------------------------

    @staticmethod
    def _value_exists_in_column(
        conn: sqlite3.Connection,
        table: str,
        column: str,
        value: str,
    ) -> dict:
        """Check whether *value* exists in *table.column*.

        Returns ``{"exact_match": bool, "near_match": str|None, "near_ratio": float|None}``.
        """
        result: dict = {"exact_match": False, "near_match": None, "near_ratio": None}
        try:
            # Sanitise identifiers (we quote them to prevent injection)
            safe_table = f'"{table}"'
            safe_col = f'"{column}"'

            # 1. Exact case-insensitive match
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT 1 FROM {safe_table} WHERE LOWER(CAST({safe_col} AS TEXT)) = LOWER(?) LIMIT 1",
                (value,),
            )
            if cursor.fetchone():
                result["exact_match"] = True
                return result

            # 2. Fuzzy: fetch distinct values and compare
            cursor.execute(
                f"SELECT DISTINCT CAST({safe_col} AS TEXT) FROM {safe_table} "
                f"WHERE {safe_col} IS NOT NULL LIMIT 500"
            )
            candidates = [row[0] for row in cursor.fetchall() if row[0] is not None]
            best_ratio = 0.0
            best_match: Optional[str] = None
            for cand in candidates:
                ratio = _levenshtein_ratio(value, cand)
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_match = cand
            if best_ratio >= _FUZZY_MATCH_THRESHOLD:
                result["near_match"] = best_match
                result["near_ratio"] = round(best_ratio, 4)
        except Exception:
            pass  # column may not exist – Layer 3 handles that
        return result

    @staticmethod
    def _table_row_count(conn: sqlite3.Connection, table: str) -> Optional[int]:
        """Return approximate row count for *table*, or None on failure."""
        try:
            cur = conn.cursor()
            cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            return cur.fetchone()[0]
        except Exception:
            return None

    @staticmethod
    def _resolve_alias(name: str, alias_map: Dict[str, str]) -> str:
        """Resolve *name* through *alias_map*; return unchanged if not an alias."""
        return alias_map.get(name.lower(), name)

    # ================================================================== #
    #  Roll-up & reporting                                                #
    # ================================================================== #

    @staticmethod
    def _roll_up(layers: Dict[str, dict]) -> str:
        """Determine overall_status from individual layer statuses.

        Rules:
            - Any FAIL in parsing / safety / identifiers / execution → REJECT
            - Any FLAG anywhere → FLAG
            - Otherwise → PASS
        """
        hard_fail_layers = {"parsing", "safety", "identifiers", "execution"}
        has_flag = False
        for name, layer in layers.items():
            st = layer.get("status", "PASS")
            if st == "FAIL":
                if name in hard_fail_layers:
                    return "REJECT"
                has_flag = True  # treat soft FAIL as FLAG
            elif st == "FLAG":
                has_flag = True
        return "FLAG" if has_flag else "PASS"

    @staticmethod
    def _error_summary(layers: Dict[str, dict]) -> Optional[str]:
        """Produce a human-readable error summary, or None if everything passed."""
        problems: List[str] = []
        for name, layer in layers.items():
            st = layer.get("status", "PASS")
            if st in ("FAIL", "FLAG"):
                problems.append(f"[{name}] {layer.get('details', st)}")
        return "\n".join(problems) if problems else None

    # ---- Pretty-print ----------------------------------------------------

    def format_verification_report(self, result: dict) -> str:
        """Return a human-readable multi-line report."""
        lines: List[str] = []
        overall = result.get("overall_status", "UNKNOWN")
        lines.append(f"=== SQL Verification Report ===")
        lines.append(f"Overall: {overall}")
        lines.append("")

        for layer_name, layer_data in result.get("layers", {}).items():
            status = layer_data.get("status", "?")
            detail = layer_data.get("details", "")
            icon = {"PASS": "✓", "FAIL": "✗", "FLAG": "⚑"}.get(status, "?")
            lines.append(f"  {icon} {layer_name:15s}  [{status}]  {detail}")

            # Show invalid identifiers
            if layer_name == "identifiers" and layer_data.get("invalid"):
                for inv in layer_data["invalid"]:
                    lines.append(
                        f"      → {inv.get('type','?')} '{inv.get('name','')}': "
                        f"{inv.get('reason','unknown')}"
                    )
            # Show join info
            if layer_name == "relationships" and layer_data.get("unmatched_fk"):
                for uj in layer_data["unmatched_fk"]:
                    lines.append(
                        f"      → {uj.get('left_table','?')}.{uj.get('left_column','?')} = "
                        f"{uj.get('right_table','?')}.{uj.get('right_column','?')}  (no FK)"
                    )
            # Show near-misses
            if layer_name == "values" and layer_data.get("near_misses"):
                for nm in layer_data["near_misses"]:
                    lines.append(
                        f"      ≈ '{nm.get('value','')}' → "
                        f"did you mean '{nm.get('near_match','')}'? "
                        f"(ratio={nm.get('near_ratio',0):.2f})"
                    )
            # Show execution result summary
            if layer_name == "execution" and layer_data.get("row_count") is not None:
                lines.append(f"      rows: {layer_data['row_count']}")

        # Error summary
        err = result.get("error_summary")
        if err:
            lines.append("")
            lines.append("--- Error Summary ---")
            lines.append(textwrap.indent(err, "  "))

        return "\n".join(lines)


# ---------------------------------------------------------------------- #
#  Module-level convenience function (matches interface spec)             #
# ---------------------------------------------------------------------- #

def verify_sql(sql: str, true_schema: dict, db_path: str = None) -> dict:
    """Convenience wrapper matching the project interface specification."""
    verifier = SQLVerifier(dialect="sqlite")
    return verifier.verify(sql, true_schema, db_path)
