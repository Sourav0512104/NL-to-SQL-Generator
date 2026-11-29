"""
Schema Retriever for Noise-Aware Text-to-SQL.

Supports lexical keyword matching, TF-IDF cosine similarity, hybrid ranking,
and oracle retrieval, along with retrieval recall/precision/F1 evaluation.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "what", "which", "who",
    "whom", "whose", "where", "when", "how", "many", "much", "all", "each",
    "every", "in", "on", "at", "by", "for", "of", "to", "from", "with",
    "and", "or", "not", "than", "that", "this", "these", "those", "have",
    "has", "had", "do", "does", "did", "show", "list", "find", "get", "give",
    "me", "tell", "number", "count", "average", "avg", "total", "sum",
    "highest", "lowest", "most", "least", "top", "last", "first",
}


def _tokenize(text: str) -> List[str]:
    """Split camelCase, snake_case, and punctuation into lowercase tokens."""
    if not text:
        return []
    # Split camelCase
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    # Split snake_case & non-alphanumeric
    tokens = re.findall(r"[a-zA-Z0-9]+", s.lower())
    # Simple singularization for matching plurals (products -> product)
    expanded: List[str] = []
    for tok in tokens:
        expanded.append(tok)
        if len(tok) > 3 and tok.endswith("ies"):
            expanded.append(tok[:-3] + "y")
        elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            expanded.append(tok[:-1])
    return expanded


def _meaningful_tokens(text: str) -> Set[str]:
    return {t for t in _tokenize(text) if t not in _STOPWORDS and len(t) > 1}


class SchemaRetriever:
    """Transparent schema retrieval baseline with keyword, TF-IDF, hybrid, and oracle modes."""

    def __init__(self, method: str = "hybrid"):
        if method not in {"tfidf", "keyword", "hybrid"}:
            raise ValueError(f"Unsupported retrieval method: {method}")
        self.method = method

    def retrieve(
        self,
        question: str,
        canonical_schema: dict,
        top_k_tables: int = 5,
        top_k_columns: int = 25,
    ) -> dict:
        """Select the most relevant tables, columns, and foreign keys under a budget."""
        tables = canonical_schema.get("tables", [])
        all_fks = canonical_schema.get("foreign_keys", [])

        if not tables:
            return {
                "retrieved_tables": [],
                "retrieved_foreign_keys": [],
                "relevance_scores": {},
                "context_budget_used": 0.0,
            }

        if self.method == "keyword":
            scores = self._keyword_match(question, canonical_schema)
        elif self.method == "tfidf":
            scores = self._tfidf_match(question, canonical_schema)
        else:
            scores = self._hybrid_match(question, canonical_schema)

        # Rank tables descending
        ranked = sorted(tables, key=lambda t: scores.get(t["name"], 0.0), reverse=True)
        selected_tables = copy.deepcopy(ranked[: min(top_k_tables, len(ranked))])

        # Also pull in 1-hop FK bridge tables if budget permits and score > 0
        selected_names = {t["name"] for t in selected_tables}
        if len(selected_tables) < top_k_tables:
            for fk in all_fks:
                if len(selected_tables) >= top_k_tables:
                    break
                if fk["from_table"] in selected_names and fk["to_table"] not in selected_names:
                    tbl = next((t for t in tables if t["name"] == fk["to_table"]), None)
                    if tbl is not None:
                        selected_tables.append(copy.deepcopy(tbl))
                        selected_names.add(tbl["name"])

        # Enforce column budget while preserving PKs and FKs
        total_cols = sum(len(t.get("columns", [])) for t in selected_tables)
        if total_cols > top_k_columns and selected_tables:
            q_tokens = _meaningful_tokens(question)
            fk_cols = {
                (fk["from_table"], fk["from_column"]) for fk in all_fks
            } | {(fk["to_table"], fk["to_column"]) for fk in all_fks}
            for tbl in selected_tables:
                cols = tbl.get("columns", [])
                scored_cols = sorted(
                    cols,
                    key=lambda c: (
                        1 if (c.get("primary_key") or (tbl["name"], c["name"]) in fk_cols) else 0,
                        self._score_column(q_tokens, c, tbl["name"]),
                    ),
                    reverse=True,
                )
                per_table_cap = max(3, top_k_columns // len(selected_tables))
                tbl["columns"] = scored_cols[:per_table_cap]

        retrieved_fks = self._include_related_fks(selected_tables, all_fks)
        budget_used = round(len(selected_tables) / max(1, len(tables)), 3)

        return {
            "retrieved_tables": selected_tables,
            "retrieved_foreign_keys": retrieved_fks,
            "relevance_scores": {k: round(float(v), 4) for k, v in scores.items()},
            "context_budget_used": budget_used,
        }

    def _score_table(self, question_tokens: Set[str], table: dict) -> float:
        """Score a table based on overlap with table name, description, and columns."""
        if not question_tokens:
            return 0.0
        t_tokens = _meaningful_tokens(f"{table['name']} {table.get('description', '')}")
        name_overlap = len(question_tokens & t_tokens)
        col_score = sum(
            self._score_column(question_tokens, c, table["name"])
            for c in table.get("columns", [])
        )
        return name_overlap * 2.0 + col_score

    def _score_column(
        self, question_tokens: Set[str], column: dict, table_name: str
    ) -> float:
        """Score a single column's lexical overlap with the question."""
        if not question_tokens:
            return 0.0
        text = f"{column['name']} {column.get('description', '')}"
        if column.get("sample_values"):
            text += " " + " ".join(str(v) for v in column["sample_values"][:3])
        c_tokens = _meaningful_tokens(text)
        overlap = len(question_tokens & c_tokens)
        return float(overlap)

    def _keyword_match(self, question: str, schema: dict) -> Dict[str, float]:
        q_tokens = _meaningful_tokens(question)
        raw = {tbl["name"]: self._score_table(q_tokens, tbl) for tbl in schema.get("tables", [])}
        max_val = max(raw.values(), default=0.0)
        if max_val > 0:
            return {k: v / max_val for k, v in raw.items()}
        return raw

    def _tfidf_match(self, question: str, schema: dict) -> Dict[str, float]:
        tables = schema.get("tables", [])
        if not tables:
            return {}

        docs = []
        for tbl in tables:
            col_text = " ".join(
                f"{c['name']} {c.get('description', '')} "
                + " ".join(str(v) for v in c.get("sample_values", [])[:3])
                for c in tbl.get("columns", [])
            )
            full_doc = " ".join(_tokenize(f"{tbl['name']} {tbl.get('description', '')} {col_text}"))
            docs.append(full_doc)

        q_doc = " ".join(_tokenize(question))
        try:
            vec = TfidfVectorizer()
            matrix = vec.fit_transform(docs + [q_doc])
            sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
            return {tbl["name"]: float(sims[i]) for i, tbl in enumerate(tables)}
        except ValueError:
            return {tbl["name"]: 0.0 for tbl in tables}

    def _hybrid_match(self, question: str, schema: dict) -> Dict[str, float]:
        kw = self._keyword_match(question, schema)
        tf = self._tfidf_match(question, schema)
        return {
            tname: 0.55 * kw.get(tname, 0.0) + 0.45 * tf.get(tname, 0.0)
            for tname in set(kw) | set(tf)
        }

    def _include_related_fks(
        self, selected_tables: List[dict], all_fks: List[dict]
    ) -> List[dict]:
        selected_names = {t["name"] for t in selected_tables}
        return [
            copy.deepcopy(fk)
            for fk in all_fks
            if fk["from_table"] in selected_names and fk["to_table"] in selected_names
        ]

    def oracle_retrieve(
        self,
        canonical_schema: dict,
        gold_tables: Optional[List[str]] = None,
        gold_columns: Optional[List[str]] = None,
    ) -> dict:
        """Oracle retrieval: return exactly the gold tables and their foreign keys."""
        tables = canonical_schema.get("tables", [])
        all_fks = canonical_schema.get("foreign_keys", [])

        if not gold_tables:
            # If no gold tables supplied, return full canonical schema as oracle
            selected_tables = copy.deepcopy(tables)
        else:
            gold_set = {t.lower() for t in gold_tables}
            selected_tables = [
                copy.deepcopy(t) for t in tables if t["name"].lower() in gold_set
            ]

        retrieved_fks = self._include_related_fks(selected_tables, all_fks)
        scores = {t["name"]: 1.0 for t in selected_tables}
        budget_used = round(len(selected_tables) / max(1, len(tables)), 3)

        return {
            "retrieved_tables": selected_tables,
            "retrieved_foreign_keys": retrieved_fks,
            "relevance_scores": scores,
            "context_budget_used": budget_used,
        }

    def measure_retrieval_quality(
        self,
        retrieved: dict,
        gold_tables: List[str],
        gold_columns: Optional[List[str]] = None,
    ) -> dict:
        """Compute Precision, Recall, and F1 of retrieved tables and columns against gold."""
        ret_tables = {t["name"].lower() for t in retrieved.get("retrieved_tables", [])}
        gold_t = {t.lower() for t in (gold_tables or [])}

        if not gold_t:
            table_prec = table_rec = table_f1 = 1.0
        else:
            tp = len(ret_tables & gold_t)
            table_prec = tp / len(ret_tables) if ret_tables else 0.0
            table_rec = tp / len(gold_t)
            table_f1 = (
                2 * table_prec * table_rec / (table_prec + table_rec)
                if (table_prec + table_rec) > 0
                else 0.0
            )

        ret_cols = {
            c["name"].lower()
            for t in retrieved.get("retrieved_tables", [])
            for c in t.get("columns", [])
        }
        gold_c = {c.split(".")[-1].lower() for c in (gold_columns or [])}
        if not gold_c:
            col_rec = 1.0
        else:
            col_rec = len(ret_cols & gold_c) / len(gold_c)

        return {
            "table_precision": round(table_prec, 4),
            "table_recall": round(table_rec, 4),
            "table_f1": round(table_f1, 4),
            "column_recall": round(col_rec, 4),
            "missing_tables": sorted(gold_t - ret_tables),
            "missing_columns": sorted(gold_c - ret_cols),
        }
