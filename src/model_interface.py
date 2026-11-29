"""
Model Interface Abstraction for Noise-Aware Text-to-SQL.

Backends:
  - MockGenerator:        Schema-aware simulator that realistically degrades under noise
  - GeminiGenerator:      Google Gemini API
  - HuggingFaceGenerator: Local HF model (+ optional QLoRA/PEFT)
"""
from __future__ import annotations

import json, os, re, time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from src.prompt_builder import PromptBuilder


class SQLGenerator(ABC):
    @abstractmethod
    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        ...


# ───────────────────────────────────────────────────────────────
# Gemini API backend
# ───────────────────────────────────────────────────────────────
class GeminiGenerator(SQLGenerator):
    def __init__(self, model_name: str = "gemini-2.0-flash", api_key: str | None = None):
        key = api_key or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise ValueError("Set GOOGLE_API_KEY env var or pass api_key.")
        import google.generativeai as genai
        genai.configure(api_key=key)
        self.model = genai.GenerativeModel(model_name)
        self.pb = PromptBuilder()

    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        prompt = self.pb.build_prompt(question, schema_context, dialect=dialect)
        t0 = time.perf_counter()
        resp = self.model.generate_content(prompt)
        latency = time.perf_counter() - t0
        raw = getattr(resp, "text", "") or ""
        parsed = self.pb.parse_model_output(raw)
        return {**parsed, "confidence": 0.90 if not parsed["abstained"] else 0.75,
                "raw_output": raw, "latency_seconds": round(latency, 3)}


# ───────────────────────────────────────────────────────────────
# HuggingFace local model backend
# ───────────────────────────────────────────────────────────────
class HuggingFaceGenerator(SQLGenerator):
    def __init__(self, model_name: str = "codellama/CodeLlama-7b-Instruct-hf",
                 adapter_path: str | None = None, quantize: bool = True,
                 device: str = "auto", max_new_tokens: int = 256):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.pb = PromptBuilder()
        self.max_new_tokens = max_new_tokens
        kw: dict = {"device_map": device}
        if quantize:
            try:
                from transformers import BitsAndBytesConfig
                kw["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4")
            except Exception:
                pass
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        base = AutoModelForCausalLM.from_pretrained(model_name, **kw)
        if adapter_path:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(base, adapter_path)
        else:
            self.model = base
        self.model.eval()

    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        import torch
        prompt = self.pb.build_prompt(question, schema_context, dialect=dialect)
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.model.device)
        t0 = time.perf_counter()
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                                      do_sample=False, pad_token_id=self.tokenizer.eos_token_id)
        latency = time.perf_counter() - t0
        raw = self.tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        parsed = self.pb.parse_model_output(raw)
        return {**parsed, "confidence": 0.80 if not parsed["abstained"] else 0.70,
                "raw_output": raw, "latency_seconds": round(latency, 3)}


# ───────────────────────────────────────────────────────────────
# Mock / template generator (schema-aware, noise-reactive)
# ───────────────────────────────────────────────────────────────
_NEAR_MATCH = {
    "order_date": ["created_date", "updated_at", "order_timestamp", "processed_date"],
    "price": ["unit_cost", "base_price", "list_price", "msrp_price"],
    "total_amount": ["gross_amount", "subtotal_amt", "net_total"],
    "unit_price": ["sale_price", "cost_per_unit", "base_unit_price"],
    "gpa": ["cumulative_gpa", "weighted_gpa", "term_score"],
    "salary": ["base_pay", "annual_comp", "gross_salary"],
    "plays": ["stream_count", "listen_total", "play_score"],
    "release_date": ["published_date", "recorded_date", "launch_date"],
    "rating": ["score_value", "review_score", "avg_stars"],
    "budget": ["allocated_budget", "dept_funding", "annual_spend"],
}

_NOISE_TABLES = {"weather_stations", "audit_logs", "shipping_zones", "temp_imports",
                 "feature_flags", "system_notifications", "warehouse_bins", "tax_jurisdictions"}


class MockGenerator(SQLGenerator):
    """Schema-aware mock that realistically degrades under noisy context."""

    def __init__(self, db_dir: str | None = None, abstain_on_missing: bool = False):
        self.db_dir = db_dir
        self.abstain_on_missing = abstain_on_missing

    @staticmethod
    def _parse_ddl(ctx: str) -> Tuple[Dict[str, List[str]], List[Tuple[str, str, str, str]]]:
        tables: Dict[str, List[str]] = {}
        fks: List[Tuple[str, str, str, str]] = []
        for blk in re.split(r"CREATE TABLE\s+", ctx, flags=re.I)[1:]:
            m = re.match(r"(\w+)\s*\((.*?)\)\s*;", blk, re.S)
            if not m:
                continue
            tname = m.group(1)
            cols: List[str] = []
            for line in m.group(2).splitlines():
                s = line.strip().rstrip(",")
                if not s:
                    continue
                fk = re.match(r"FOREIGN KEY\s*\((\w+)\)\s*REFERENCES\s+(\w+)\((\w+)\)", s, re.I)
                if fk:
                    fks.append((tname, fk.group(1), fk.group(2), fk.group(3)))
                    continue
                cm = re.match(r"(\w+)\s+\w+", s)
                if cm:
                    cols.append(cm.group(1))
            tables[tname] = cols
        return tables, fks

    @staticmethod
    def _distractor(cols: List[str], pref: str) -> str | None:
        for d in _NEAR_MATCH.get(pref, []):
            if d in cols:
                return d
        return None

    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        t0 = time.perf_counter()
        q = question.lower().strip()
        tables, fks = self._parse_ddl(schema_context)
        all_cols = {c for cs in tables.values() for c in cs}
        has_noise = bool(set(tables) & _NOISE_TABLES)
        has_stale = "[DEPRECATED" in schema_context

        sql: str | None = None
        reasoning = ""
        conf = 0.88

        def _dcol(tbl_cols, pref):
            d = self._distractor(tbl_cols, pref)
            return (d, True) if d else (pref, False)

        # ── patterns ──
        if "product" in q and any(w in q for w in ("highest", "top", "most")) and any(w in q for w in ("sales", "revenue")):
            if "products" in tables and "order_items" in tables:
                has_fk = any(f[0] == "order_items" and f[2] == "products" for f in fks)
                if not has_fk and self.abstain_on_missing:
                    reasoning = "FK between order_items and products missing."
                elif not has_fk:
                    sql = ("SELECT p.name, SUM(oi.quantity * oi.unit_price) AS rev "
                           "FROM products p JOIN order_items oi ON p.id = oi.prod_id "
                           "GROUP BY p.name ORDER BY rev DESC LIMIT 5;")
                    reasoning = "Hallucinated join key (FK omitted)."; conf = 0.48
                else:
                    pc, d = _dcol(tables["order_items"], "unit_price")
                    sql = (f"SELECT p.name, ROUND(SUM(oi.quantity * oi.{pc} * (1.0 - oi.discount)), 2) AS rev\n"
                           "FROM products p JOIN order_items oi ON p.product_id = oi.product_id\n"
                           "GROUP BY p.product_id, p.name ORDER BY rev DESC LIMIT 5;")
                    reasoning = f"Used oi.{pc}" + (" (near-match distractor)" if d else ".")
                    conf = 0.60 if d else 0.92
            elif not self.abstain_on_missing:
                sql = ("SELECT p.name, SUM(oi.quantity*oi.unit_price) AS rev "
                       "FROM products p JOIN order_items oi ON p.product_id=oi.product_id "
                       "GROUP BY p.name ORDER BY rev DESC LIMIT 5;")
                reasoning = "Hallucinated tables (missing from context)."; conf = 0.40
            else:
                reasoning = "products or order_items missing."

        elif "customer" in q and "country" in q:
            if "customers" in tables and "country" in tables.get("customers", []):
                sql = "SELECT country, COUNT(*) AS cnt FROM customers GROUP BY country ORDER BY cnt DESC;"
                reasoning = "Grouped customers by country."
            else:
                reasoning = "customers.country missing."

        elif "average" in q and "price" in q and "category" in q:
            if "products" in tables:
                pc, d = _dcol(tables["products"], "price")
                sql = f"SELECT category, ROUND(AVG({pc}), 2) AS avg_p FROM products GROUP BY category ORDER BY avg_p DESC;"
                reasoning = f"Averaged {pc}" + (" (distracted)" if d else "."); conf = 0.60 if d else 0.91
            else:
                reasoning = "products missing."

        elif "order" in q and "2024" in q:
            if "orders" in tables:
                dc, d = _dcol(tables["orders"], "order_date")
                if dc in tables["orders"]:
                    sql = f"SELECT COUNT(*) AS cnt FROM orders WHERE {dc} >= '2024-01-01' AND {dc} <= '2024-12-31';"
                    reasoning = f"Filtered by {dc}" + (" (distractor)" if d else "."); conf = 0.55 if d else 0.93
                else:
                    reasoning = "order_date column missing."
            else:
                reasoning = "orders table missing."

        elif "customer" in q and "delivered" in q:
            if "customers" in tables and "orders" in tables:
                ac, d = _dcol(tables["orders"], "total_amount")
                sql = (f"SELECT c.name, ROUND(SUM(o.{ac}), 2) AS spent FROM customers c "
                       f"JOIN orders o ON c.customer_id=o.customer_id WHERE o.status='delivered' "
                       f"GROUP BY c.customer_id, c.name ORDER BY spent DESC LIMIT 5;")
                reasoning = f"Joined customers/orders using {ac}."
            else:
                reasoning = "customers or orders missing."

        elif "rating" in q and ("review" in q or "above" in q):
            if "products" in tables and "reviews" in tables:
                sql = ("SELECT p.name, ROUND(AVG(r.rating),2) AS avg_r, COUNT(*) AS cnt "
                       "FROM products p JOIN reviews r ON p.product_id=r.product_id "
                       "GROUP BY p.product_id, p.name HAVING AVG(r.rating)>4.0 AND COUNT(*)>=2 ORDER BY avg_r DESC;")
                reasoning = "Joined products/reviews with HAVING."
            else:
                reasoning = "products or reviews missing."

        elif "never" in q and "ordered" in q:
            if "products" in tables and "order_items" in tables:
                sql = ("SELECT p.product_id, p.name FROM products p "
                       "WHERE p.product_id NOT IN (SELECT DISTINCT product_id FROM order_items);")
                reasoning = "Anti-join subquery."
            else:
                reasoning = "products or order_items missing."

        elif "gpa" in q and "department" in q:
            if "students" in tables and "departments" in tables:
                gc, d = _dcol(tables["students"], "gpa")
                sql = (f"SELECT d.name, ROUND(AVG(s.{gc}),2) AS avg_gpa FROM departments d "
                       f"JOIN students s ON d.dept_id=s.major_dept_id GROUP BY d.dept_id, d.name ORDER BY avg_gpa DESC;")
                reasoning = f"Used {gc}" + (" (distractor)" if d else "."); conf = 0.60 if d else 0.90
            else:
                reasoning = "students or departments missing."

        elif "professor" in q and ("highest" in q or "salary" in q):
            if "professors" in tables:
                sc, d = _dcol(tables["professors"], "salary")
                sql = f"SELECT name, title, {sc} FROM professors ORDER BY {sc} DESC LIMIT 5;"
                reasoning = f"Sorted by {sc}."
            else:
                reasoning = "professors missing."

        elif "graduate" in q and "course" in q:
            if "courses" in tables:
                sql = "SELECT COUNT(*) AS cnt FROM courses WHERE level='graduate';"
                reasoning = "Counted graduate courses."
            else:
                reasoning = "courses missing."

        elif "computer science" in q and ("professor" in q or "course" in q):
            needed = {"courses", "departments", "teaching_assignments", "professors"}
            if needed.issubset(tables):
                sql = ("SELECT c.name AS course, p.name AS professor, ta.semester, ta.year "
                       "FROM courses c JOIN departments d ON c.dept_id=d.dept_id "
                       "JOIN teaching_assignments ta ON c.course_id=ta.course_id "
                       "JOIN professors p ON ta.prof_id=p.prof_id WHERE d.name='Computer Science';")
                reasoning = "4-table join for CS courses."
            else:
                reasoning = f"Missing tables: {needed - set(tables)}"

        elif "song" in q and any(w in q for w in ("most plays", "top", "highest")):
            if "songs" in tables:
                pc, d = _dcol(tables["songs"], "plays")
                sql = f"SELECT title, {pc} FROM songs ORDER BY {pc} DESC LIMIT 5;"
                reasoning = f"Top songs by {pc}."
            else:
                reasoning = "songs missing."

        elif "artist" in q and "plays" in q:
            if {"artists", "albums", "songs"}.issubset(tables):
                pc, d = _dcol(tables["songs"], "plays")
                sql = (f"SELECT ar.name, SUM(s.{pc}) AS total FROM artists ar "
                       "JOIN albums al ON ar.artist_id=al.artist_id "
                       f"JOIN songs s ON al.album_id=s.album_id GROUP BY ar.artist_id, ar.name ORDER BY total DESC;")
                reasoning = "Aggregated plays across artists->albums->songs."
            else:
                reasoning = "artists/albums/songs chain incomplete."

        elif "playlist" in q and "public" in q:
            if "playlists" in tables and "playlist_songs" in tables:
                sql = ("SELECT p.name, COUNT(ps.song_id) AS cnt FROM playlists p "
                       "JOIN playlist_songs ps ON p.playlist_id=ps.playlist_id "
                       "WHERE p.is_public=1 GROUP BY p.playlist_id, p.name ORDER BY cnt DESC;")
                reasoning = "Public playlists song count."
            else:
                reasoning = "playlists or playlist_songs missing."

        elif "artist" in q and "genre" in q:
            if "artists" in tables:
                sql = "SELECT genre, COUNT(*) AS cnt FROM artists GROUP BY genre ORDER BY cnt DESC;"
                reasoning = "Grouped artists by genre."
            else:
                reasoning = "artists missing."

        elif "album" in q and ("2021" in q or "after" in q):
            if "albums" in tables:
                rc, d = _dcol(tables["albums"], "release_date")
                sql = (f"SELECT al.title, ar.name, al.{rc} FROM albums al "
                       f"JOIN artists ar ON al.artist_id=ar.artist_id WHERE al.{rc}>'2021-12-31' ORDER BY al.{rc} DESC;")
                reasoning = f"Filtered by {rc}."
            else:
                reasoning = "albums missing."

        # Fallback
        if sql is None and not reasoning:
            q_words = set(re.findall(r"[a-z]+", q))
            best, best_s = None, -1
            for tn, tc in tables.items():
                s = sum(1 for w in q_words if w in tn or any(w in c for c in tc))
                if s > best_s:
                    best_s, best = s, tn
            if best and best_s > 0:
                cols = ", ".join(tables[best][:4]) or "*"
                if "how many" in q or "count" in q:
                    sql = f"SELECT COUNT(*) FROM {best};"
                else:
                    sql = f"SELECT {cols} FROM {best} LIMIT 10;"
                reasoning = f"Best-matching table '{best}'."
                conf = 0.55
            else:
                reasoning = "No matching tables in schema context."

        if has_noise or has_stale:
            conf = max(0.30, conf - 0.18)
            if sql:
                reasoning += " [noisy context]"

        return {"sql": sql, "abstained": sql is None, "reasoning": reasoning,
                "confidence": round(conf, 2),
                "raw_output": json.dumps({"sql": sql, "reasoning": reasoning}),
                "latency_seconds": round(time.perf_counter() - t0, 4)}


def get_generator(backend: str = "mock", **kw) -> SQLGenerator:
    b = (backend or "mock").strip().lower()
    if b == "mock":
        return MockGenerator(**kw)
    if b == "gemini":
        return GeminiGenerator(**kw)
    if b in ("huggingface", "hf"):
        return HuggingFaceGenerator(**kw)
    raise ValueError(f"Unknown backend: {backend}")
