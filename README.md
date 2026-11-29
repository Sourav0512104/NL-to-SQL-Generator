# Noise-Aware Text-to-SQL

A research workbench and evaluation framework demonstrating how a **local Small Language Model (`Qwen/Qwen2.5-Coder-1.5B-Instruct`)** degrades when generating SQL from noisy, ambiguous, or incomplete schema context retrieved from external database descriptions — and how deterministic verification and Phase-2 LoRA fine-tuning mitigate hallucinations.

---

## Selected Baseline Model

* **Model:** **`Qwen/Qwen2.5-Coder-1.5B-Instruct`** (1.54B parameters, open-weights, HuggingFace Transformers)
* **Precision & Memory:** Loads in `torch.bfloat16` with `low_cpu_mem_usage=True` (**~3.1 GB RAM** on CPU), fitting comfortably on an **8 GB RAM** laptop.
* **Phase-2 Continuity:** Supports PEFT/LoRA adapter loading (`SLM_ADAPTER_PATH`) on the exact same base model so Phase-1 baseline errors and Phase-2 fine-tuned improvements are directly comparable.
* **No cloud LLM APIs** (Gemini, OpenAI, etc.) and **no simulators** are used.

---

## Core Research Agenda

1. **Phase 1 (Baseline & Failure Analysis — Current):**
   - Run **`Qwen/Qwen2.5-Coder-1.5B-Instruct`** on **BIRD-SQL** (`dev` split) and curated multi-table databases.
   - Inject **7 controlled schema noise categories** across **3 severity levels** (`low`, `medium`, `high`) into the retrieved schema context.
   - Measure Execution Accuracy (EX), Valid SQL Rate, Schema Hallucination Rate, and Abstention F1 using a **7-layer deterministic SQL verifier**.
2. **Phase 2 (Fine-Tuning & Mitigation — Upcoming):**
   - Fine-tune `Qwen/Qwen2.5-Coder-1.5B-Instruct` with LoRA (SFT + DPO) on clean vs. noisy schema pairs to enforce schema grounding and appropriate abstention, then re-run the identical benchmark.

---

## Dataset Setup

> **Note:** Large SQLite database files and `data/` are excluded via `.gitignore`. Generate and download them locally after cloning:

```bash
python -m src.sample_databases
python -m src.bird_loader
```

- `sample_databases` creates 3 curated SQLite databases (`ecommerce`, `university`, `music`) in `data/databases/`.
- `bird_loader` downloads the official **BIRD-SQL** dev split (`dev.zip`, 1,534 questions) into `data/bird/dev/` and copies the top 5 BIRD databases (`card_games`, `codebase_community`, `formula_1`, `student_club`, `thrombosis_prediction`) into `data/databases/`.

---

## Installation & Startup

### 1. Install Python & Node Dependencies
```bash
pip install -r requirements.txt
cd frontend
npm install
cd ..
```

### 2. Start the FastAPI Backend (Terminal 1)
```bash
python -m uvicorn api.server:app --port 8000
```
*(First startup downloads `Qwen/Qwen2.5-Coder-1.5B-Instruct` ~3.1 GB from HuggingFace and loads it into memory. Wait until `[SLM] Qwen/Qwen2.5-Coder-1.5B-Instruct loaded successfully` appears.)*

### 3. Start the Next.js Frontend (Terminal 2)
```bash
cd frontend
npm run dev
```
Open **[http://localhost:3000](http://localhost:3000)** in your browser.

---

## How to Inference a SQL Query

### Via the Web UI (`http://localhost:3000`)
1. Open the **Query Workbench** tab.
2. Select a **Target Database** (e.g., `ecommerce` or a BIRD-SQL database like `card_games`).
3. Choose an example from **Load Benchmark Example** or type your own natural language question.
4. Select **Retrieval Context Mode** (`Oracle`, `Clean`, or `Noisy` with chosen noise categories and severity).
5. Click **Run Text-to-SQL Pipeline**. The backend runs all 6 stages (schema retrieval → noise injection → `Qwen2.5-Coder-1.5B-Instruct` generation → 7-layer verification → SQLite execution) and displays the SQL, verification table, and query results.

### Via Python CLI
```python
from src.pipeline import NLToSQLPipeline

pipe = NLToSQLPipeline()  # loads Qwen/Qwen2.5-Coder-1.5B-Instruct
res = pipe.run_single(
    question="How many customers are in each country?",
    db_id="ecommerce",
    context_mode="Noisy",
    noise_config={
        "noise_types": ["irrelevant_injection", "near_match_distractors"],
        "severity": "medium",
    },
)
print("SQL:", res["generation"]["sql"])
print("Verification:", res["verification"]["overall_status"])
```

---

## Complete Presentation & UI Navigation Guide

Use this structured script for your Phase-1 presentation (5–7 minutes):

### Part 1 — Introduce the Problem & Architecture (1 min)
* **What to say:**
  > *"Text-to-SQL systems in the real world don't receive clean, hand-picked schemas. A retriever pulls table descriptions, column notes, and sample values from external metadata stores — which often contain irrelevant tables, near-match column names, stale deprecation notes, or missing foreign keys. Small open-weights models like `Qwen2.5-Coder-1.5B-Instruct` frequently hallucinate columns, pick wrong join keys, or fail to abstain when evidence is missing. In Phase 1, we built a complete 6-stage pipeline, a 7-category noise generator, and a 7-layer deterministic SQL verifier on BIRD-SQL + curated databases to expose these exact failure modes before fine-tuning the same model in Phase 2."*
* **Point to the top-right badge:** Shows `Qwen2.5-Coder-1.5B-Instruct` running locally.

### Part 2 — Show Ground-Truth Databases (`Schema Explorer` tab) (1 min)
* **What to click:**
  1. Click **Schema Explorer** in the top navigation bar.
  2. Click **`ecommerce`** and then a **BIRD-SQL** database such as **`card_games`** or **`formula_1`**.
  3. Toggle **Raw DDL** vs. **Table View**.
* **What to explain:**
  > *"Here are our 8 loaded SQLite databases — 3 curated schemas and 5 official BIRD-SQL dev databases. Notice the primary keys, foreign key relationships, and sample values. This is the clean ground truth before retrieval and noise injection."*

### Part 3 — Live Clean vs. Noisy Failure (`Query Workbench` tab) (2 min)
* **What to click:**
  1. Click **Query Workbench**.
  2. Select **`ecommerce`** and pick *"How many orders were placed in 2024?"* or *"Which five products had the highest total sales revenue?"*.
  3. Set **Retrieval Context Mode** to **`Clean`** → click **Run Text-to-SQL Pipeline**. Show **Generated SQL**, **7-Layer Deterministic Verification**, and **Query Execution Output**.
  4. Switch **Retrieval Context Mode** to **`Noisy`**, check **`Irrelevant Injection`** + **`Near-Match Distractors`** (or **`Required Element Omission`**), set **Severity** to **`Medium`** or **`High`**, and click **Run Text-to-SQL Pipeline**.
  5. Toggle between **Retrieved Schema DDL** and **Noise Perturbation Log** at the bottom.
* **What to explain:**
  > *"On the exact same question and the exact same local `Qwen2.5-Coder-1.5B-Instruct` model, injecting near-match distractors or omitting a required foreign key causes the baseline model to pick wrong columns, hallucinate identifiers, or fail to abstain — and our 7-layer verifier immediately catches and rejects it."*

### Part 4 — Direct 3-Way Comparison (`Side-by-Side` tab) (1 min)
* **What to click:** Click **Side-by-Side** → select **`ecommerce`** or **`formula_1`** → click a quick-load question pill → set **Noise Severity** to **`Medium`** → click **Compare**.
* **What to explain:**
  > *"This runs `Oracle`, `Clean`, and `Noisy` side by side, showing how execution accuracy, confidence, and verifier status degrade as schema noise increases."*

### Part 5 — Quantitative Baseline & Noise Taxonomy (`Benchmark Metrics` & `Noise Taxonomy` tabs) (1–2 min)
* **What to click:**
  1. Click **Benchmark Metrics** to show KPI cards and **Execution Accuracy vs. Hallucination Rate** across `oracle`, `clean`, and all 7 noise types.
  2. Click **Noise Taxonomy** to show the 7 perturbation categories and their `low` / `medium` / `high` configurations.
* **What to explain:**
  > *"These metrics establish our Phase-1 baseline. In Phase 2, we will fine-tune this exact `Qwen2.5-Coder-1.5B-Instruct` model using LoRA (SFT + DPO) on clean and noisy schema pairs so it learns to ignore distractors and abstain when required schema elements are missing."*

---

## Project Structure

```text
├── api/
│   └── server.py                # FastAPI REST backend
├── configs/
│   ├── example_questions.yaml   # Curated benchmark questions
│   └── noise_config.yaml        # 7 noise types × 3 severity configs
├── frontend/                    # Next.js TypeScript + Tailwind UI
│   └── src/
│       ├── app/                 # App Router pages & layout
│       ├── components/          # Workbench, Compare, Explorer, Metrics, Taxonomy
│       └── lib/                 # Typed API client & interfaces
├── results/
│   ├── phase1_benchmark.json    # Phase-1 evaluation metrics
│   └── phase1_report.md         # Markdown summary report
└── src/
    ├── bird_loader.py           # Official BIRD-SQL dev downloader
    ├── evaluation.py            # EM, EX, Hallucination, Abstention F1
    ├── model_interface.py       # HuggingFaceGenerator (Qwen2.5-Coder-1.5B-Instruct)
    ├── noise_generator.py       # 7-category schema noise injector
    ├── pipeline.py              # 6-stage orchestrator
    ├── prompt_builder.py        # Fixed prompt contract & JSON parser
    ├── retriever.py             # Hybrid lexical + TF-IDF schema retriever
    ├── run_phase1_benchmark.py  # CLI benchmark runner
    ├── sample_databases.py      # Sample SQLite DB generator
    └── sql_verifier.py          # 7-layer deterministic SQL verifier
```
