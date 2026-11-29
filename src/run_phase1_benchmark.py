"""
Phase-1 Benchmark Runner: Noise-Aware Text-to-SQL Baseline Evaluation.

Runs the baseline model across:
  - Clean retrieved context
  - Oracle context
  - All 7 noise types x 3 severities (low, medium, high)
on both BIRD dev examples and the 3 sample databases, saving results to results/.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import yaml
from src.bird_loader import prepare_bird_benchmark_examples
from src.pipeline import NLToSQLPipeline


def load_sample_examples() -> list:
    path = os.path.join(ROOT, "configs", "example_questions.yaml")
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    out = []
    for db_id, items in raw.items():
        for ex in items:
            out.append({
                "db_id": db_id,
                "question": ex["question"],
                "gold_tables": ex.get("gold_tables", []),
                "gold_columns": ex.get("gold_columns", []),
                "reference_sql": ex.get("reference_sql", ""),
                "source": "sample",
            })
    return out


def main(backend: str = "mock", include_bird: bool = True, bird_per_db: int = 3):
    pipe = NLToSQLPipeline(generator_backend=backend)
    examples = load_sample_examples()

    if include_bird:
        bird_dbs = ["card_games", "codebase_community", "formula_1", "student_club", "thrombosis_prediction"]
        bird_exs = prepare_bird_benchmark_examples(db_ids=bird_dbs, per_db=bird_per_db)
        print(f"Loaded {len(examples)} sample examples + {len(bird_exs)} BIRD dev examples.")
        examples.extend(bird_exs)
    else:
        print(f"Loaded {len(examples)} sample examples.")

    summary = pipe.run_benchmark(examples)

    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    json_out = os.path.join(ROOT, "results", "phase1_benchmark.json")
    md_out = os.path.join(ROOT, "results", "phase1_report.md")

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    report = pipe.evaluator.generate_report(summary)
    with open(md_out, "w", encoding="utf-8") as f:
        f.write(report)

    print(report)
    print(f"\nSaved JSON -> {json_out}")
    print(f"Saved Report -> {md_out}")


if __name__ == "__main__":
    main()
