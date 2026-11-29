"""
Stable Prompt Contract Builder and Output Parser for Noise-Aware Text-to-SQL.

Maintains a single fixed prompt template across baseline, SFT, and DPO evaluations
so model comparisons remain unconfounded.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional


class PromptBuilder:
    """Builds prompts and parses model responses consistently across all experiments."""

    def __init__(self, dialect: str = "sqlite"):
        self.dialect = dialect

    def build_system_prompt(self) -> str:
        """Return the fixed system prompt enforcing schema grounding and abstention."""
        return (
            f"You are a careful {self.dialect.upper()} Text-to-SQL assistant.\n"
            "Your task is to translate a natural-language question into a valid, read-only SQL query "
            "using ONLY the database schema provided below.\n\n"
            "Strict Rules:\n"
            "1. Use ONLY table names, column names, and foreign-key relationships explicitly present in the provided schema.\n"
            "2. NEVER invent, guess, or hallucinate tables, columns, or values not supported by the schema.\n"
            "3. Ignore irrelevant tables, duplicate entries, or misleading comments if structural evidence (column types, keys) clarifies the true schema.\n"
            "4. If an essential table, column, or join path required to answer the question is missing from the provided schema, "
            "you MUST abstain instead of fabricating a query.\n"
            "5. Respond ONLY with a valid JSON object containing exactly two keys:\n"
            '   - "sql": the SQL query string, or null if you must abstain due to insufficient schema evidence\n'
            '   - "reasoning": a brief explanation of the tables/columns used, or which required evidence is missing'
        )

    def format_schema_as_ddl(self, schema_context: dict) -> str:
        """Format retrieved or canonical schema as CREATE TABLE DDL statements."""
        tables = schema_context.get("retrieved_tables", schema_context.get("tables", []))
        fks = schema_context.get("retrieved_foreign_keys", schema_context.get("foreign_keys", []))
        table_names = {t["name"] for t in tables}

        blocks: List[str] = []
        for tbl in tables:
            tname = tbl["name"]
            lines = []
            if tbl.get("description"):
                lines.append(f"-- {tbl['description']}")
            lines.append(f"CREATE TABLE {tname} (")

            col_lines = []
            for col in tbl.get("columns", []):
                parts = [f"  {col['name']} {col.get('type', 'TEXT')}"]
                if col.get("primary_key"):
                    parts.append("PRIMARY KEY")
                elif col.get("nullable") is False:
                    parts.append("NOT NULL")
                comments = []
                if col.get("description"):
                    comments.append(col["description"])
                if col.get("sample_values"):
                    samples = ", ".join(repr(v) for v in col["sample_values"][:3])
                    comments.append(f"samples: {samples}")
                line = " ".join(parts)
                if comments:
                    line += f" -- {'; '.join(comments)}"
                col_lines.append(line)

            for fk in fks:
                if fk.get("from_table") == tname and fk.get("to_table") in table_names:
                    col_lines.append(
                        f"  FOREIGN KEY ({fk['from_column']}) "
                        f"REFERENCES {fk['to_table']}({fk['to_column']})"
                    )

            lines.append(",\n".join(col_lines))
            lines.append(");")
            blocks.append("\n".join(lines))

        return "\n\n".join(blocks)

    def format_schema_as_text(self, schema_context: dict) -> str:
        """Format retrieved schema as concise natural-language bullet points."""
        tables = schema_context.get("retrieved_tables", schema_context.get("tables", []))
        fks = schema_context.get("retrieved_foreign_keys", schema_context.get("foreign_keys", []))

        lines: List[str] = []
        for tbl in tables:
            cols_str = ", ".join(
                f"{c['name']} ({c.get('type', 'TEXT')})"
                for c in tbl.get("columns", [])
            )
            lines.append(f"Table {tbl['name']}: {cols_str}")
        if fks:
            lines.append("Relationships:")
            for fk in fks:
                lines.append(
                    f"  {fk['from_table']}.{fk['from_column']} -> {fk['to_table']}.{fk['to_column']}"
                )
        return "\n".join(lines)

    def build_prompt(
        self,
        question: str,
        schema_context: Any,
        dialect: Optional[str] = None,
    ) -> str:
        """Build the complete prompt string for SQL generation."""
        active_dialect = dialect or self.dialect
        system = self.build_system_prompt()
        if isinstance(schema_context, dict):
            schema_str = self.format_schema_as_ddl(schema_context)
        else:
            schema_str = str(schema_context)

        return (
            f"{system}\n\n"
            f"### SQL Dialect\n{active_dialect.upper()}\n\n"
            f"### Retrieved Database Schema\n```sql\n{schema_str}\n```\n\n"
            f"### Natural Language Question\n{question}\n\n"
            f"### Response (JSON)\n"
        )

    def parse_model_output(self, raw_output: str) -> Dict[str, Any]:
        """Extract SQL, abstention flag, and reasoning from JSON, fenced code, or raw SQL."""
        if not raw_output or not raw_output.strip():
            return {
                "sql": None,
                "abstained": True,
                "reasoning": "Empty output from model.",
            }

        text = raw_output.strip()

        # 1. Try JSON parsing (direct or inside ```json ... ``` block)
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
        json_candidate = json_match.group(1) if json_match else text
        if not json_match:
            brace_match = re.search(r"\{.*\}", text, re.DOTALL)
            if brace_match:
                json_candidate = brace_match.group(0)

        try:
            parsed = json.loads(json_candidate)
            if isinstance(parsed, dict):
                sql = parsed.get("sql")
                reasoning = str(parsed.get("reasoning", ""))
                if sql is None or (isinstance(sql, str) and sql.strip().lower() in ("", "null", "none", "abstain")):
                    return {
                        "sql": None,
                        "abstained": True,
                        "reasoning": reasoning or "Insufficient schema evidence.",
                    }
                return {
                    "sql": str(sql).strip().rstrip(";") + ";",
                    "abstained": False,
                    "reasoning": reasoning,
                }
        except (json.JSONDecodeError, TypeError):
            pass

        # 2. Check explicit abstention phrases
        lower = text.lower()
        if any(phrase in lower for phrase in ("cannot answer", "insufficient evidence", "abstain", "missing required")):
            if "select " not in lower:
                return {
                    "sql": None,
                    "abstained": True,
                    "reasoning": text,
                }

        # 3. Fallback: extract SQL from ```sql ... ``` or bare SELECT/WITH statement
        sql_block = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
        if sql_block:
            candidate_sql = sql_block.group(1).strip()
            return {
                "sql": candidate_sql.rstrip(";") + ";",
                "abstained": False,
                "reasoning": "Extracted from SQL code block.",
            }

        sel_match = re.search(r"\b(WITH|SELECT)\b.*", text, re.DOTALL | re.IGNORECASE)
        if sel_match:
            candidate_sql = sel_match.group(0).strip()
            return {
                "sql": candidate_sql.rstrip(";") + ";",
                "abstained": False,
                "reasoning": "Extracted raw SQL statement.",
            }

        return {
            "sql": None,
            "abstained": True,
            "reasoning": f"Could not parse SQL from model output: {text[:120]}",
        }
