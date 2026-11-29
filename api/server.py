"""
FastAPI Backend for Noise-Aware Text-to-SQL.

Exposes the 6-stage local SLM pipeline, BIRD-SQL & sample databases,
7-layer SQL verifier, noise taxonomy, and Phase-1 benchmark results
to the Next.js frontend.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# Ensure project root is on sys.path
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.pipeline import NLToSQLPipeline
from src.prompt_builder import PromptBuilder

app = FastAPI(
    title="Noise-Aware Text-to-SQL API",
    description="Local Qwen2.5-Coder-1.5B-Instruct Text-to-SQL research workbench with schema noise injection and 7-layer verification.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_DIR = os.path.join(ROOT_DIR, "data", "databases")
CONFIG_PATH = os.path.join(ROOT_DIR, "configs", "noise_config.yaml")
EXAMPLES_PATH = os.path.join(ROOT_DIR, "configs", "example_questions.yaml")
BIRD_DEV_JSON = os.path.join(ROOT_DIR, "data", "bird", "dev", "dev.json")
BENCHMARK_JSON = os.path.join(ROOT_DIR, "results", "phase1_benchmark.json")

SAMPLE_DBS = {"ecommerce", "university", "music"}

# Load local Qwen2.5-Coder-1.5B-Instruct model (with optional Phase-2 LoRA adapter)
_model_name = os.environ.get("SLM_MODEL", "Qwen/Qwen2.5-Coder-1.5B-Instruct")
_adapter_path = os.environ.get("SLM_ADAPTER_PATH") or None

pipeline = NLToSQLPipeline(
    generator_backend="huggingface",
    db_dir=DB_DIR,
    config_path=CONFIG_PATH,
    model_name=_model_name,
    adapter_path=_adapter_path,
)

pb = PromptBuilder(dialect="sqlite")


def _torch_available() -> Dict[str, Any]:
    try:
        import torch
        return {
            "torch_installed": True,
            "cuda_available": bool(torch.cuda.is_available()),
            "device_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
        }
    except ImportError:
        return {
            "torch_installed": False,
            "cuda_available": False,
            "device_name": "CPU (PyTorch not installed)",
        }


def _list_db_ids() -> List[str]:
    if not os.path.isdir(DB_DIR):
        return []
    return sorted(
        os.path.splitext(f)[0]
        for f in os.listdir(DB_DIR)
        if f.endswith(".db")
    )


def _load_curated_examples() -> Dict[str, List[dict]]:
    if not os.path.exists(EXAMPLES_PATH):
        return {}
    with open(EXAMPLES_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _load_bird_examples(db_id: str, limit: int = 12) -> List[dict]:
    if not os.path.exists(BIRD_DEV_JSON):
        return []
    try:
        with open(BIRD_DEV_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        out: List[dict] = []
        for item in data:
            if item.get("db_id") == db_id:
                q = item.get("question", "")
                if item.get("evidence"):
                    q_full = f"{q} (Hint: {item['evidence']})"
                else:
                    q_full = q
                out.append({
                    "question": q,
                    "evidence": item.get("evidence", ""),
                    "question_with_evidence": q_full,
                    "reference_sql": item.get("SQL", ""),
                    "difficulty": item.get("difficulty", "unknown"),
                    "source": "BIRD-SQL dev",
                })
                if len(out) >= limit:
                    break
        return out
    except Exception:
        return []


# ── Request Models ──────────────────────────────────────────────

class GenerateRequest(BaseModel):
    question: str = Field(..., min_length=1)
    db_id: str
    context_mode: str = Field("Clean", pattern="^(Clean|Noisy|Oracle|clean|noisy|oracle)$")
    noise_types: List[str] = Field(default_factory=list)
    severity: str = Field("medium", pattern="^(low|medium|high)$")
    seed: int = 42
    gold_tables: Optional[List[str]] = None
    gold_columns: Optional[List[str]] = None
    reference_sql: Optional[str] = None


class CompareRequest(BaseModel):
    question: str = Field(..., min_length=1)
    db_id: str
    noise_types: List[str] = Field(
        default_factory=lambda: ["irrelevant_injection", "near_match_distractors"]
    )
    severity: str = Field("medium", pattern="^(low|medium|high)$")
    gold_tables: Optional[List[str]] = None
    gold_columns: Optional[List[str]] = None
    reference_sql: Optional[str] = None


# ── Endpoints ───────────────────────────────────────────────────

@app.get("/api/health")
def health():
    gen_info = pipeline.generator.get_info()
    return {
        "status": "ok",
        "generator": gen_info,
        "hardware": _torch_available(),
        "database_count": len(_list_db_ids()),
        "has_bird_dev": os.path.exists(BIRD_DEV_JSON),
        "has_benchmark_results": os.path.exists(BENCHMARK_JSON),
    }


@app.get("/api/databases")
def list_databases():
    db_ids = _list_db_ids()
    items = []
    for db_id in db_ids:
        try:
            schema = pipeline.get_schema(db_id)
            table_count = len(schema.get("tables", []))
            fk_count = len(schema.get("foreign_keys", []))
        except Exception:
            table_count = 0
            fk_count = 0
        items.append({
            "db_id": db_id,
            "source": "Sample" if db_id in SAMPLE_DBS else "BIRD-SQL",
            "table_count": table_count,
            "fk_count": fk_count,
        })
    return {"databases": items}


@app.get("/api/schema/{db_id}")
def get_schema(db_id: str):
    if db_id not in _list_db_ids():
        raise HTTPException(status_code=404, detail=f"Database '{db_id}' not found.")
    schema = pipeline.get_schema(db_id)
    ddl = pb.format_schema_as_ddl(schema)
    return {"schema": schema, "ddl": ddl}


@app.get("/api/examples")
def list_all_examples():
    curated = _load_curated_examples()
    return {"curated": curated}


@app.get("/api/examples/{db_id}")
def get_examples_for_db(db_id: str):
    curated = _load_curated_examples().get(db_id, [])
    bird = _load_bird_examples(db_id, limit=15)
    return {
        "db_id": db_id,
        "examples": [
            {**ex, "source": "Curated"} for ex in curated
        ] + bird,
    }


@app.get("/api/noise-taxonomy")
def get_noise_taxonomy():
    if not os.path.exists(CONFIG_PATH):
        return {"noise_types": {}}
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    return cfg


@app.get("/api/benchmark/results")
def get_benchmark_results():
    if not os.path.exists(BENCHMARK_JSON):
        raise HTTPException(status_code=404, detail="Phase-1 benchmark results not found.")
    with open(BENCHMARK_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data


@app.post("/api/generate")
def generate_sql(req: GenerateRequest):
    if req.db_id not in _list_db_ids():
        raise HTTPException(status_code=404, detail=f"Database '{req.db_id}' not found.")

    noise_cfg = None
    if req.context_mode.lower() == "noisy" and req.noise_types:
        noise_cfg = {
            "noise_types": req.noise_types,
            "severity": req.severity,
            "seed": req.seed,
        }

    result = pipeline.run_single(
        question=req.question,
        db_id=req.db_id,
        context_mode=req.context_mode.capitalize(),
        noise_config=noise_cfg,
        gold_tables=req.gold_tables,
        gold_columns=req.gold_columns,
        reference_sql=req.reference_sql,
    )

    ddl = pb.format_schema_as_ddl(result["retrieved_context"])
    noise_summary = (
        pipeline.noise_gen.get_noise_summary(result["noise_result"])
        if result.get("noise_result")
        else "No noise applied (clean retrieved schema)."
    )

    return {
        **result,
        "schema_ddl": ddl,
        "noise_summary": noise_summary,
    }


@app.post("/api/compare")
def compare_modes(req: CompareRequest):
    if req.db_id not in _list_db_ids():
        raise HTTPException(status_code=404, detail=f"Database '{req.db_id}' not found.")

    comp = pipeline.get_comparison(
        question=req.question,
        db_id=req.db_id,
        gold_tables=req.gold_tables,
        gold_columns=req.gold_columns,
        reference_sql=req.reference_sql,
        noise_types=req.noise_types,
        severity=req.severity,
    )

    formatted = {}
    for mode, res in comp.items():
        formatted[mode] = {
            **res,
            "schema_ddl": pb.format_schema_as_ddl(res["retrieved_context"]),
            "noise_summary": (
                pipeline.noise_gen.get_noise_summary(res["noise_result"])
                if res.get("noise_result")
                else "No noise applied."
            ),
        }
    return {"comparison": formatted}
