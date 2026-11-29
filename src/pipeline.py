"""
End-to-end pipeline orchestrator for Noise-Aware Text-to-SQL.
Connects all 6 stages: Schema → Retrieval → Noise → Generation → Verification → Evaluation.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from src.evaluation import Evaluator
from src.model_interface import get_generator
from src.noise_generator import NoiseGenerator
from src.prompt_builder import PromptBuilder
from src.retriever import SchemaRetriever
from src.schema_normalizer import enrich_schema_with_samples, extract_schema
from src.sql_verifier import SQLVerifier


class NLToSQLPipeline:
    def __init__(self, generator_backend="huggingface", db_dir=None, config_path=None,
                 retrieval_method="hybrid", **gen_kw):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.db_dir = db_dir or os.path.join(root, "data", "databases")
        config_path = config_path or os.path.join(root, "configs", "noise_config.yaml")
        self.retriever = SchemaRetriever(method=retrieval_method)
        self.noise_gen = NoiseGenerator(config_path=config_path)
        self.prompt_builder = PromptBuilder(dialect="sqlite")
        self.generator = get_generator(generator_backend, **gen_kw)
        self.verifier = SQLVerifier(dialect="sqlite")
        self.evaluator = Evaluator(dialect="sqlite")
        self._sc: Dict[str, dict] = {}

    def get_schema(self, db_id):
        if db_id not in self._sc:
            db_path = os.path.join(self.db_dir, f"{db_id}.db")
            s = extract_schema(db_path)
            s = enrich_schema_with_samples(s, db_path, 3)
            self._sc[db_id] = s
        return self._sc[db_id]

    def run_single(self, question, db_id, context_mode="Clean", noise_config=None,
                   gold_tables=None, gold_columns=None, reference_sql=None):
        db_path = os.path.join(self.db_dir, f"{db_id}.db")
        ts = self.get_schema(db_id)
        if context_mode.lower() == "oracle":
            ret = self.retriever.oracle_retrieve(ts, gold_tables, gold_columns)
        else:
            ret = self.retriever.retrieve(question, ts)
        ret_q = self.retriever.measure_retrieval_quality(ret, gold_tables or [], gold_columns) if gold_tables else None

        noise_res = None; is_ans = True
        if noise_config and noise_config.get("noise_types"):
            noise_res = self.noise_gen.apply_multiple_noise(
                ret, noise_config["noise_types"], noise_config.get("severity", "medium"),
                gold_tables=gold_tables, gold_columns=gold_columns,
                seed=noise_config.get("seed", 42))
            ctx = noise_res["noisy_schema"]; is_ans = noise_res.get("is_answerable", True)
        else:
            ctx = ret

        ddl = self.prompt_builder.format_schema_as_ddl(ctx)
        prompt = self.prompt_builder.build_prompt(question, ctx)
        gen = self.generator.generate(question, ddl)

        verif = None
        if gen.get("sql") and not gen.get("abstained"):
            verif = self.verifier.verify(gen["sql"], ts, db_path)

        ev = None
        if reference_sql:
            ev = self.evaluator.evaluate_single(gen,
                {"sql": reference_sql, "is_answerable": is_ans,
                 "gold_tables": gold_tables or [], "gold_columns": gold_columns or []}, db_path)

        return {"question": question, "db_id": db_id, "context_mode": context_mode,
                "retrieved_context": ctx, "retrieval_metrics": ret_q,
                "noise_result": noise_res, "is_answerable": is_ans,
                "prompt": prompt, "generation": gen,
                "verification": verif, "evaluation": ev}

    def run_benchmark(self, examples, noise_types=None, severities=None):
        noise_types = noise_types or list(self.noise_gen.config.keys())
        severities = severities or ["low", "medium", "high"]
        preds, refs, db_paths = [], [], {}
        for idx, ex in enumerate(examples):
            db_id = ex["db_id"]; db_paths[db_id] = os.path.join(self.db_dir, f"{db_id}.db")
            ba = {"question": ex["question"], "db_id": db_id,
                  "gold_tables": ex.get("gold_tables", []),
                  "gold_columns": ex.get("gold_columns", []),
                  "reference_sql": ex.get("reference_sql", "")}
            for label, mode, nc in [
                ("oracle", "Oracle", None), ("clean", "Clean", None)
            ] + [(nt, "Noisy", {"noise_types": [nt], "severity": sv, "seed": 42 + idx})
                 for nt in noise_types for sv in severities]:
                r = self.run_single(**ba, context_mode=mode, noise_config=nc)
                preds.append({**r["generation"], "db_id": db_id, "noise_type": label, "severity": nc.get("severity", "none") if nc else "none"})
                refs.append({"db_id": db_id, "sql": ex["reference_sql"],
                             "is_answerable": r["is_answerable"],
                             "noise_type": label, "severity": nc.get("severity", "none") if nc else "none"})
        summary = self.evaluator.evaluate_batch(preds, refs, db_paths)
        clean_ex = summary.get("per_noise_type", {}).get("clean", {}).get("execution_accuracy", 0)
        for nt, m in summary.get("per_noise_type", {}).items():
            if nt not in ("clean", "oracle"):
                m["robustness_retention"] = self.evaluator.compute_robustness_retention(clean_ex, m["execution_accuracy"])
        return summary

    def get_comparison(self, question, db_id, gold_tables=None, gold_columns=None,
                       reference_sql=None, noise_types=None, severity="medium"):
        noise_types = noise_types or ["irrelevant_injection", "near_match_distractors"]
        return {
            "Clean": self.run_single(question, db_id, "Clean", None, gold_tables, gold_columns, reference_sql),
            "Noisy": self.run_single(question, db_id, "Noisy",
                                     {"noise_types": noise_types, "severity": severity},
                                     gold_tables, gold_columns, reference_sql),
            "Oracle": self.run_single(question, db_id, "Oracle", None, gold_tables, gold_columns, reference_sql),
        }
