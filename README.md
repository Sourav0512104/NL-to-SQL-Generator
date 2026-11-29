# Noise-Aware Text-to-SQL Generation with Small Language Models

A research framework and interactive demonstration for evaluating and improving the robustness of **Small Language Models (SLMs)** on **Natural Language-to-SQL (NL-to-SQL)** generation when the retrieved database schema context is **noisy, incomplete, or misleading**.

> **Project Status:** Phase 1 (Controlled Noise Benchmark, 7-Layer Deterministic Verifier, Phase-1 Baseline Evaluation, BIRD-SQL Integration, and Interactive Gradio Demo) is complete. Phase 2 will add QLoRA Supervised Fine-Tuning (SFT) and Direct Preference Optimization (DPO).

---

## Table of Contents
1. [Problem & Motivation](#1-problem--motivation)
2. [System Architecture](#2-system-architecture)
3. [Repository Structure](#3-repository-structure)
4. [Datasets: What Is Included & How to Reproduce](#4-datasets-what-is-included--how-to-reproduce)
5. [Installation & Quickstart](#5-installation--quickstart)
6. [Configuring the Gemini API (Optional)](#6-configuring-the-gemini-api-optional)
7. [Running the Phase-1 Benchmark](#7-running-the-phase-1-benchmark)
8. [Interactive Demo UI Guide](#8-interactive-demo-ui-guide)
9. [Step-by-Step Live Demonstration Script](#9-step-by-step-live-demonstration-script)
10. [Phase-1 Baseline Results](#10-phase-1-baseline-results)
11. [Phase-2 Roadmap](#11-phase-2-roadmap)

---

## 1. Problem & Motivation

In production NL-to-SQL systems, a schema retriever selects a subset of tables, columns, and foreign-key relationships before passing them to a language model. Real-world retrieval is imperfect and introduces **schema noise**:
- **Irrelevant schema injection** (unrelated tables/columns)
- **Near-match distractors** (e.g., `created_date` alongside `order_date`)
- **Required-element omission** (missing tables, columns, or join paths)
- **Misleading descriptions** (inaccurate or inverted documentation)
- **Stale / inconsistent metadata** (deprecated names or conflicting notes)
- **Value-level distractors** (sample values sourced from the wrong column)
- **Duplication & ordering noise** (repeated entries and distractors placed first)

This project benchmarks how models degrade across all **7 noise categories × 3 severity levels (`low`, `medium`, `high`)**, verifies candidate SQL with a **7-layer deterministic verifier**, and makes schema noise visible through an interactive web UI.

---

## 2. System Architecture

| Stage | Module | Responsibility |
|---|---|---|
| **1. Schema Preparation** | `src/schema_normalizer.py` | Extracts canonical tables, column types, PKs, nullability, FKs, and sample cell values from SQLite DBs. |
| **2. Schema Retrieval** | `src/retriever.py` | Ranks and selects relevant schema elements using hybrid lexical + TF-IDF cosine similarity (plus `oracle_retrieve`). |
| **3. Noise Construction** | `src/noise_generator.py` | Applies controlled, labeled perturbations (`configs/noise_config.yaml`) and tracks `is_answerable`. |
| **4. Model Generation** | `src/model_interface.py` & `src/prompt_builder.py` | Fixed prompt contract supporting `MockGenerator` (noise-reactive baseline), `GeminiGenerator`, and `HuggingFaceGenerator`. |
| **5. Deterministic Verification** | `src/sql_verifier.py` | 7-layer checker: Parsing (`sqlglot`), Read-Only Safety, Identifier Validation, FK Join Checks, Value Grounding, Execution, and `EXPLAIN QUERY PLAN`. |
| **6. Evaluation & Demo** | `src/evaluation.py`, `src/pipeline.py`, `demo/app.py` | Computes EM, EX, Valid SQL Rate, Hallucination Rate, Abstention P/R/F1, Coverage, Selective Accuracy, and Robustness Retention. |

---

## 3. Repository Structure

```text
nlp_el/
├── configs/
│   ├── noise_config.yaml              # 7 noise types x 3 severity level definitions
│   └── example_questions.yaml         # 24 curated questions across sample DBs
├── data/
│   ├── databases/                     # SQLite DBs used by the demo & benchmark
│   └── bird/                          # BIRD-SQL dev split (downloaded via bird_loader.py)
├── demo/
│   └── app.py                         # Interactive 5-tab Gradio web application
├── results/
│   ├── phase1_benchmark.json          # Raw Phase-1 benchmark metrics
│   └── phase1_report.md               # Markdown Phase-1 evaluation report
├── src/
│   ├── __init__.py
│   ├── bird_loader.py                 # Downloads & integrates BIRD-SQL dev split
│   ├── evaluation.py                  # Metric computation & report generation
│   ├── model_interface.py             # Mock, Gemini API, and HuggingFace backends
│   ├── noise_generator.py             # 7-category schema perturbation engine
│   ├── pipeline.py                    # End-to-end 6-stage orchestrator
│   ├── prompt_builder.py              # Fixed prompt template & JSON/SQL output parser
│   ├── retriever.py                   # Keyword, TF-IDF, hybrid, and oracle retriever
│   ├── run_phase1_benchmark.py        # CLI runner for Phase-1 benchmark
│   ├── sample_databases.py            # Generates ecommerce.db, university.db, music.db
│   ├── schema_normalizer.py           # SQLite canonical schema extractor
│   └── sql_verifier.py                # 7-layer deterministic SQL verifier
├── Noise_Aware_Text_to_SQL_Research_Plan.md
├── requirements.txt
└── README.md
```

---

## 4. Datasets: Not Included in Git & How to Set Up

> **Important:** The `data/` directory (SQLite `.db` / `.sqlite` files and downloaded BIRD archives) is **excluded from this Git repository** via `.gitignore` because individual BIRD databases (up to ~570 MB) exceed GitHub's 100 MB per-file limit. After cloning, run the two commands below to generate and download all datasets locally.

### A. Generate the 3 Domain Sample Databases
Creates `ecommerce.db`, `university.db`, and `music.db` inside `data/databases/` (~1 second, deterministic, paired with 24 curated questions in `configs/example_questions.yaml`):

```bash
python -m src.sample_databases
```

### B. Download & Integrate the BIRD-SQL Dev Dataset
Downloads the official **BIRD-SQL dev split** (`dev.zip`, ~346 MB — **1,534 questions** across **11 real-world SQLite databases**), extracts it to `data/bird/dev/`, prints dataset statistics, and copies the top 5 BIRD databases (`card_games`, `codebase_community`, `formula_1`, `student_club`, `thrombosis_prediction`) into `data/databases/` for the demo UI:

```bash
python -m src.bird_loader
```

Useful `bird_loader` flags:
```bash
python -m src.bird_loader --stats   # Print BIRD dev statistics without re-downloading
python -m src.bird_loader --copy    # Re-copy top 5 BIRD databases into data/databases/
```

*(Manual fallback: if automated download fails due to network restrictions, download `https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip`, extract it so `dev.json` and `dev_databases/` sit inside `data/bird/dev/`, and run `python -m src.bird_loader --copy`.)*

---

## 5. Installation & Quickstart

### Prerequisites
- Python **3.10+** (tested on Python 3.14)
- `pip` and internet access (for installing packages and downloading BIRD-SQL)

### Step-by-Step Setup

```bash
# 1. Clone the repository
git clone <your-repo-url>
cd nlp_el

# 2. (Recommended) Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Generate the 3 domain sample databases (data/databases/*.db)
python -m src.sample_databases

# 5. Download the official BIRD-SQL dev dataset (~346 MB) and copy top 5 DBs to data/databases/
python -m src.bird_loader

# 6. Launch the interactive Gradio demo
python demo/app.py
```

Once launched, open your browser to:
**http://127.0.0.1:7860**

---

## 6. Configuring the Gemini API (Optional)

By default, `demo/app.py` checks for a Gemini API key in your environment.
- **If no API key is set**, it automatically falls back to **`Mock (Template-based)`** (`MockGenerator`), which simulates an unaligned SLM offline so you can demo noise degradation anywhere without an internet connection or API quota.
- **If an API key is set**, it uses **`Gemini API`** (`gemini-2.0-flash` via `google-generativeai`).

### Where to Set Your API Key

Do **not** hardcode your API key in source files. Set it in the same terminal session right before running `python demo/app.py`:

**Windows PowerShell:**
```powershell
$env:GOOGLE_API_KEY="YOUR_GEMINI_API_KEY_HERE"
python demo/app.py
```

**Windows Command Prompt (cmd):**
```cmd
set GOOGLE_API_KEY=YOUR_GEMINI_API_KEY_HERE
python demo/app.py
```

**macOS / Linux:**
```bash
export GOOGLE_API_KEY="YOUR_GEMINI_API_KEY_HERE"
python demo/app.py
```

*(Both `GOOGLE_API_KEY` and `GEMINI_API_KEY` are supported by `src/model_interface.py`.)*

Verify which backend is active by looking at the header banner at the top of the UI:
`Generator Backend: Gemini API` or `Generator Backend: Mock (Template-based)`.

---

## 7. Running the Phase-1 Benchmark

To run the full automated evaluation across Clean, Oracle, and all 7 noise types × 3 severities (on 24 sample questions + 15 BIRD dev questions = 897 total evaluations):

```bash
python -m src.run_phase1_benchmark
```

This outputs a summary table to the terminal and saves:
- `results/phase1_benchmark.json`
- `results/phase1_report.md`

---

## 8. Interactive Demo UI Guide

The Gradio app (`http://127.0.0.1:7860`) has **5 tabs**:

### Tab 1: `🔬 Single Query`
Inspect every stage of the pipeline on one question at a time.

**Left Column (Inputs):**
- **`Natural Language Question`**: Type any question or load an example.
- **`🗄️ Database`**: Switch between the 5 BIRD databases (`card_games`, `codebase_community`, `formula_1`, `student_club`, `thrombosis_prediction`) and 3 sample databases (`ecommerce`, `university`, `music`).
- **`📋 Context Mode`**:
  - `Clean`: Hybrid lexical + TF-IDF retrieval.
  - `Noisy`: Applies selected noise perturbations to the retrieved schema.
  - `Oracle`: Supplies only the gold tables and FKs.
- **`🎛️ Noise Control Panel`**:
  - **`Noise Types (for Noisy mode)`**: Multi-select any of the 7 noise types.
  - **`Severity`**: `low`, `medium`, or `high`.
- **`🎯 Gold Standard (Optional)`**: `Gold Tables (JSON list)`, `Gold Columns (JSON list)`, and `Reference SQL` (auto-filled when loading examples; hidden from the model during inference and used only for evaluation).
- **`📚 Example Questions`**: Pick a question from **`Load an example`** and click **`📥 Load Example`**.
- **`🚀 Generate SQL`**: Runs retrieval → noise injection → prompt building → SQL generation → 7-layer verification → DB execution → evaluation.

**Right Column (Outputs):**
- **`📋 Schema Context` / `🎛️ Noise Details`**:
  - Color/icon-coded schema: `✅` gold relevant, `🔹` retrieved non-gold, `❌` injected noise, `🔴 Missing Elements` (struck-through omitted fields).
  - `🎛️ Noise Details` reports every perturbation applied and whether the context remains **🟢 Answerable** or **🔴 NOT Answerable**.
- **`💻 Generated SQL`**: Displays the SQL query, model confidence, and reasoning (or `🤚 Model Abstained`).
- **`✅ Verification Results`**: 7-row table (`SQL Parsing`, `Statement Safety`, `Identifier Validation`, `Join Relationships`, `Value Grounding`, `Execution Check`, `Query Plan`) showing `✅ PASS`, `⚠️ FLAG`, or `❌ FAIL`.
- **`📊 Query Results`**: Live SQLite result rows (up to 50) or execution error.
- **`📈 Evaluation`**: Exact Match, Execution Accuracy, Valid SQL, and Schema Hallucination status.

### Tab 2: `⚖️ Side-by-Side Comparison`
Run the **same question** simultaneously under **`Clean`**, **`Noisy`**, and **`Oracle`** conditions in a single scrollable comparison view.

### Tab 3: `🗄️ Database Explorer`
Select any database and click **`🔍 View Schema`** to inspect all tables, column types, primary keys (`🔑 PK`), nullability, sample values, and foreign keys.

### Tab 4: `📈 Metrics Dashboard`
Select a database and number of examples (`1`–`10`), then click **`📊 Generate Metrics`** to run a live mini-benchmark and render Plotly bar charts for **Valid SQL Rate** and **Execution Success Rate** across `Clean`, `Noisy (Medium)`, and `Oracle`.

### Tab 5: `📖 Noise Taxonomy`
A reference table summarizing all 7 noise types, 3 severity levels, and research motivation.

---

## 9. Step-by-Step Live Demonstration Script

1. **Introduce the Data (`📖 Noise Taxonomy` → `🗄️ Database Explorer`)**:
   - Briefly show the 7 noise categories in `📖 Noise Taxonomy`.
   - Open `🗄️ Database Explorer`, select `ecommerce` (or `formula_1` from BIRD), and click `🔍 View Schema`.
2. **Clean Baseline (`🔬 Single Query`)**:
   - Select `ecommerce` → load **`5. How many orders were placed in 2024?...`** (`📥 Load Example`).
   - Keep `Clean` mode and click `🚀 Generate SQL` → succeeds with `order_date` and passes all 7 verification layers.
3. **Near-Match Distractor Failure (`🔬 Single Query`)**:
   - Keep the same question, switch to `Noisy`, check **`near_match_distractors`** and **`irrelevant_injection`** (`medium`), and click `🚀 Generate SQL`.
   - Point out the injected `❌ weather_stations` table and `❌ created_date` / `❌ updated_at` distractors in `📋 Schema Context`, and show how the model picks the wrong column and gets flagged by `✅ Verification Results`.
4. **Missing Evidence / Hallucination (`🔬 Single Query`)**:
   - Load **`1. Which five products had the highest total sales revenue?...`**, switch to `Noisy`, check **`required_element_omission`** (`high`), and click `🚀 Generate SQL`.
   - Show `🔴 This context is NOT answerable` in `🎛️ Noise Details` and how the verifier catches hallucinated join keys.
5. **Side-by-Side & Metrics (`⚖️ Side-by-Side Comparison` → `📈 Metrics Dashboard`)**:
   - Run `⚖️ Run Comparison` on `How many orders were placed in 2024?` to contrast `Clean`, `Noisy`, and `Oracle`.
   - Open `📈 Metrics Dashboard` and click `📊 Generate Metrics`.

---

## 10. Phase-1 Baseline Results

From `python -m src.run_phase1_benchmark` (897 evaluations across 24 sample + 15 BIRD dev questions):

| Condition / Noise Type | Count | Execution Accuracy | Hallucination Rate | Abstention Rate |
|---|---:|---:|---:|---:|
| **Oracle** | 39 | 41.0% | 24.3% | 5.1% |
| **Clean Retrieval** | 39 | 41.0% | 27.0% | 5.1% |
| **Near-Match Distractors** | 117 | **23.9%** | **33.3%** | 5.1% |
| **Required-Element Omission** | 117 | **0.0%** | 23.6% | 23.9% |
| **Irrelevant Injection** | 117 | 41.0% | 29.3% | 0.9% |
| **Overall (All Conditions)** | **897** | **38.5%** | **27.7%** | **7.0%** |

---

## 11. Phase-2 Roadmap

- Construct mixed clean/noisy SFT training splits from BIRD + Spider (preventing question/database leakage).
- Fine-tune an open-weights SLM (e.g., CodeLlama-7B / Qwen2.5-Coder / Phi-3) using **4-bit QLoRA**.
- Build hard-negative preference pairs (grounded SQL vs. near-match distractor SQL; appropriate abstention vs. hallucination) and apply **DPO alignment**.
- Re-run ablations (`Baseline` vs. `SFT` vs. `SFT + DPO` vs. `Full Pipeline + Verifier`) with bootstrap confidence intervals.
