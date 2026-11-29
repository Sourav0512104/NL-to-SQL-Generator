"""
Noise-Aware Text-to-SQL Demo Application
Interactive Gradio UI for demonstrating the full pipeline.
"""

import os
import sys
import json
import yaml
import sqlite3
import traceback

import gradio as gr
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from src.schema_normalizer import extract_schema, format_schema_for_prompt, enrich_schema_with_samples, format_schema_for_display
from src.noise_generator import NoiseGenerator
from src.retriever import SchemaRetriever
from src.prompt_builder import PromptBuilder
from src.sql_verifier import SQLVerifier
from src.model_interface import get_generator
from src.evaluation import Evaluator
from src.pipeline import NLToSQLPipeline

# ── Global State ──────────────────────────────────────────────
DB_DIR = os.path.join(PROJECT_ROOT, "data", "databases")
CONFIG_DIR = os.path.join(PROJECT_ROOT, "configs")
NOISE_CONFIG_PATH = os.path.join(CONFIG_DIR, "noise_config.yaml")
EXAMPLES_PATH = os.path.join(CONFIG_DIR, "example_questions.yaml")

# Initialize components
noise_gen = NoiseGenerator(NOISE_CONFIG_PATH)
retriever = SchemaRetriever(method="hybrid")
prompt_builder = PromptBuilder(dialect="sqlite")
verifier = SQLVerifier(dialect="sqlite")
evaluator = Evaluator()

# Try to initialize the generator (fallback to mock)
try:
    generator = get_generator("gemini")
    GENERATOR_BACKEND = "Gemini API"
except Exception:
    generator = get_generator("mock")
    GENERATOR_BACKEND = "Mock (Template-based)"

# Cache schemas
_schema_cache = {}
_examples_cache = None


def get_available_databases():
    """List available SQLite databases."""
    dbs = []
    if os.path.isdir(DB_DIR):
        for f in sorted(os.listdir(DB_DIR)):
            if f.endswith(".db"):
                dbs.append(f.replace(".db", ""))
    return dbs


def get_schema(db_id: str) -> dict:
    """Get cached canonical schema for a database."""
    if db_id not in _schema_cache:
        db_path = os.path.join(DB_DIR, f"{db_id}.db")
        schema = extract_schema(db_path)
        schema = enrich_schema_with_samples(schema, db_path, samples_per_column=3)
        _schema_cache[db_id] = schema
    return _schema_cache[db_id]


def get_example_questions():
    """Load example questions from YAML and merge curated BIRD dev examples."""
    global _examples_cache
    if _examples_cache is None:
        merged = {}
        if os.path.exists(EXAMPLES_PATH):
            with open(EXAMPLES_PATH, "r", encoding="utf-8") as f:
                merged = yaml.safe_load(f) or {}
        try:
            from src.bird_loader import load_bird_examples
            bird_exs = load_bird_examples("dev")
            available = set(get_available_databases())
            for ex in bird_exs:
                db_id = ex.get("db_id", "")
                if db_id in available:
                    bucket = merged.setdefault(db_id, [])
                    if len(bucket) < 10:
                        bucket.append(ex)
        except Exception:
            pass
        _examples_cache = merged
    return _examples_cache or {}


def load_example(db_id, example_idx):
    """Load a specific example question."""
    examples = get_example_questions()
    db_examples = examples.get(db_id, [])
    if 0 <= example_idx < len(db_examples):
        ex = db_examples[example_idx]
        return (
            ex.get("question", ""),
            json.dumps(ex.get("gold_tables", []), indent=2),
            json.dumps(ex.get("gold_columns", []), indent=2),
            ex.get("reference_sql", ""),
        )
    return "", "[]", "[]", ""


# ── Core Pipeline Function ───────────────────────────────────

def run_pipeline(
    question: str,
    db_id: str,
    context_mode: str,
    noise_types: list,
    severity: str,
    gold_tables_json: str,
    gold_columns_json: str,
    reference_sql: str,
):
    """Run the full NL-to-SQL pipeline and return all outputs for the UI."""
    if not question.strip():
        return ("⚠️ Please enter a question.", "", "", "", "", "", None, "")

    db_path = os.path.join(DB_DIR, f"{db_id}.db")
    if not os.path.exists(db_path):
        return ("⚠️ Database not found.", "", "", "", "", "", None, "")

    try:
        gold_tables = json.loads(gold_tables_json) if gold_tables_json.strip() else []
        gold_columns = json.loads(gold_columns_json) if gold_columns_json.strip() else []
    except json.JSONDecodeError:
        gold_tables, gold_columns = [], []

    schema = get_schema(db_id)

    # ── Step 1: Retrieve schema context ─────────────────────
    if context_mode == "Oracle":
        retrieved = retriever.oracle_retrieve(schema, gold_tables, gold_columns)
        context_label = "🟢 Oracle Context (all gold elements provided)"
    elif context_mode == "Clean":
        retrieved = retriever.retrieve(question, schema)
        context_label = "🔵 Clean Retrieved Context"
    else:  # Noisy
        retrieved = retriever.retrieve(question, schema)
        context_label = f"🔴 Noisy Context ({', '.join(noise_types)}, severity={severity})"

    # ── Step 2: Apply noise if requested ────────────────────
    noise_result = None
    if context_mode == "Noisy" and noise_types:
        noise_result = noise_gen.apply_multiple_noise(
            retrieved, noise_types, severity,
            gold_tables=gold_tables, gold_columns=gold_columns,
        )
        schema_for_prompt = noise_result["noisy_schema"]
    else:
        schema_for_prompt = retrieved

    # ── Step 3: Build prompt ────────────────────────────────
    prompt = prompt_builder.build_prompt(question, schema_for_prompt)

    # ── Step 4: Generate SQL ────────────────────────────────
    schema_text = prompt_builder.format_schema_as_ddl(schema_for_prompt)
    gen_result = generator.generate(question, schema_text)

    # ── Step 5: Verify SQL ──────────────────────────────────
    verification = None
    if gen_result.get("sql") and not gen_result.get("abstained"):
        verification = verifier.verify(gen_result["sql"], schema, db_path)

    # ── Step 6: Execute and get results ─────────────────────
    exec_result_df = None
    exec_error = None
    if gen_result.get("sql") and not gen_result.get("abstained"):
        try:
            conn = sqlite3.connect(db_path)
            conn.execute("PRAGMA query_only = ON")
            df = pd.read_sql_query(gen_result["sql"], conn, params=None)
            conn.close()
            if len(df) > 50:
                df = df.head(50)
            exec_result_df = df
        except Exception as e:
            exec_error = str(e)

    # ── Step 7: Evaluate if reference provided ──────────────
    eval_result = None
    if reference_sql.strip() and gen_result.get("sql"):
        try:
            eval_result = evaluator.evaluate_single(
                {"sql": gen_result.get("sql"), "abstained": gen_result.get("abstained", False)},
                {"sql": reference_sql, "is_answerable": True, "gold_tables": gold_tables, "gold_columns": gold_columns},
                db_path,
            )
        except Exception:
            eval_result = None

    # ── Format outputs ──────────────────────────────────────

    # Schema context display
    schema_display = _format_schema_display(schema_for_prompt, noise_result, gold_tables)

    # SQL output display
    sql_display = _format_sql_display(gen_result)

    # Verification display
    verify_display = _format_verification_display(verification) if verification else (
        "🤚 **Model abstained** — no SQL to verify" if gen_result.get("abstained")
        else "⚠️ No SQL generated"
    )

    # Noise summary
    noise_summary = ""
    if noise_result:
        noise_summary = _format_noise_summary(noise_result)

    # Results table
    results_md = ""
    if exec_result_df is not None:
        results_md = f"**Query returned {len(exec_result_df)} rows:**\n\n"
        results_md += exec_result_df.to_markdown(index=False)
    elif exec_error:
        results_md = f"❌ **Execution Error:** `{exec_error}`"
    elif gen_result.get("abstained"):
        results_md = "🤚 Model abstained — insufficient evidence in schema context."

    # Evaluation display
    eval_display = _format_eval_display(eval_result) if eval_result else ""

    # Full prompt (for transparency)
    prompt_display = f"```\n{prompt}\n```"

    return (
        context_label,
        schema_display,
        sql_display,
        verify_display,
        noise_summary,
        results_md,
        exec_result_df,
        eval_display,
    )


def run_comparison(question, db_id, noise_types, severity,
                   gold_tables_json, gold_columns_json, reference_sql):
    """Run the same question under Clean, Noisy, and Oracle conditions."""
    results = {}
    for mode in ["Clean", "Noisy", "Oracle"]:
        out = run_pipeline(
            question, db_id, mode, noise_types, severity,
            gold_tables_json, gold_columns_json, reference_sql,
        )
        results[mode] = out

    comparison_md = "# Side-by-Side Comparison\n\n"
    for mode in ["Clean", "Noisy", "Oracle"]:
        label, schema_disp, sql_disp, verify_disp, noise_sum, res_md, _, eval_disp = results[mode]
        comparison_md += f"## {label}\n\n"
        comparison_md += f"### Generated SQL\n{sql_disp}\n\n"
        comparison_md += f"### Verification\n{verify_disp}\n\n"
        if res_md:
            comparison_md += f"### Results\n{res_md}\n\n"
        if eval_disp:
            comparison_md += f"### Evaluation\n{eval_disp}\n\n"
        comparison_md += "---\n\n"

    return comparison_md


# ── Formatting Helpers ────────────────────────────────────────

def _format_schema_display(schema_context, noise_result, gold_tables):
    """Format schema context with color-coded annotations."""
    lines = []
    tables = schema_context.get("retrieved_tables", schema_context.get("tables", []))
    added_elements = set()
    removed_names = set()
    if noise_result:
        for el in noise_result.get("added_elements", []):
            added_elements.add(el.get("name", ""))
        for el in noise_result.get("removed_elements", []):
            removed_names.add(el.get("name", ""))

    gold_set = set(gold_tables) if gold_tables else set()

    for table in tables:
        tname = table.get("name", "unknown")
        if tname in added_elements:
            icon = "❌"
            tag = " *(noise — injected)*"
        elif tname in gold_set:
            icon = "✅"
            tag = " *(gold — relevant)*"
        else:
            icon = "🔹"
            tag = ""

        lines.append(f"### {icon} `{tname}`{tag}")
        cols = table.get("columns", [])
        for col in cols:
            cname = col.get("name", "?")
            ctype = col.get("type", "")
            pk = " 🔑" if col.get("primary_key") else ""
            desc = f' — *{col["description"]}*' if col.get("description") else ""
            sample = ""
            if col.get("sample_values"):
                vals = ", ".join(str(v) for v in col["sample_values"][:3])
                sample = f" (e.g. {vals})"

            if cname in added_elements:
                lines.append(f"  - ❌ `{cname}` {ctype}{pk}{desc}{sample} *(noise)*")
            else:
                lines.append(f"  - `{cname}` {ctype}{pk}{desc}{sample}")
        lines.append("")

    if removed_names:
        lines.append("### 🔴 Missing Elements (omitted by noise)")
        for name in removed_names:
            lines.append(f"  - ~~`{name}`~~ *(removed)*")
        lines.append("")

    # Foreign keys
    fks = schema_context.get("retrieved_foreign_keys", schema_context.get("foreign_keys", []))
    if fks:
        lines.append("### 🔗 Foreign Key Relationships")
        for fk in fks:
            lines.append(f"  - `{fk['from_table']}.{fk['from_column']}` → `{fk['to_table']}.{fk['to_column']}`")

    return "\n".join(lines)


def _format_sql_display(gen_result):
    """Format the generated SQL for display."""
    if gen_result.get("abstained"):
        reasoning = gen_result.get("reasoning", "No specific reason given.")
        return f"🤚 **Model Abstained**\n\n*Reason:* {reasoning}"

    sql = gen_result.get("sql", "")
    reasoning = gen_result.get("reasoning", "")
    confidence = gen_result.get("confidence")

    md = f"```sql\n{sql}\n```\n"
    if confidence is not None:
        md += f"\n**Confidence:** {confidence:.0%}\n"
    if reasoning:
        md += f"\n**Reasoning:** {reasoning}\n"
    return md


def _format_verification_display(verification):
    """Format verification results with icons."""
    if not verification:
        return "No verification performed."

    overall = verification.get("overall_status", "UNKNOWN")
    icon_map = {"PASS": "✅", "FAIL": "❌", "FLAG": "⚠️", "SKIP": "⏭️"}
    overall_icon = icon_map.get(overall, "❓")

    lines = [f"## {overall_icon} Overall: **{overall}**\n"]

    layer_names = [
        ("parsing", "SQL Parsing"),
        ("safety", "Statement Safety"),
        ("identifiers", "Identifier Validation"),
        ("relationships", "Join Relationships"),
        ("values", "Value Grounding"),
        ("execution", "Execution Check"),
        ("query_plan", "Query Plan"),
    ]

    layers = verification.get("layers", {})
    for key, label in layer_names:
        layer = layers.get(key, {})
        status = layer.get("status", "SKIP")
        icon = icon_map.get(status, "❓")
        details = layer.get("details", "")
        invalid = layer.get("invalid", [])
        row_count = layer.get("row_count")

        line = f"| {icon} | **{label}** | {status} | {details}"
        if invalid:
            line += f" Invalid: `{'`, `'.join(invalid)}`"
        if row_count is not None:
            line += f" ({row_count} rows)"
        line += " |"
        lines.append(line)

    # Build as a table
    header = "| Status | Layer | Result | Details |\n|--------|-------|--------|---------|\n"
    table_lines = []
    for key, label in layer_names:
        layer = layers.get(key, {})
        status = layer.get("status", "SKIP")
        icon = icon_map.get(status, "❓")
        details = layer.get("details", "")
        invalid = layer.get("invalid", [])
        row_count = layer.get("row_count")

        detail_text = details
        if invalid:
            detail_text += f" Hallucinated: `{'`, `'.join(invalid)}`"
        if row_count is not None:
            detail_text += f" ({row_count} rows returned)"

        table_lines.append(f"| {icon} | {label} | {status} | {detail_text} |")

    error_summary = verification.get("error_summary")
    footer = ""
    if error_summary:
        footer = f"\n\n> ⚠️ **Error Summary:** {error_summary}"

    return header + "\n".join(table_lines) + footer


def _format_noise_summary(noise_result):
    """Format noise application summary."""
    labels = noise_result.get("noise_labels", [])
    if not labels:
        return ""

    lines = ["## 🎛️ Applied Noise\n"]
    for label in labels:
        ntype = label.get("type", "unknown").replace("_", " ").title()
        severity = label.get("severity", "?")
        details = label.get("details", "")
        lines.append(f"- **{ntype}** (severity: {severity}): {details}")

    is_answerable = noise_result.get("is_answerable", True)
    if not is_answerable:
        lines.append("\n> 🔴 **This context is NOT answerable** — required elements were removed.")
    else:
        lines.append("\n> 🟢 **This context IS still answerable** — required elements are present.")

    return "\n".join(lines)


def _format_eval_display(eval_result):
    """Format evaluation results."""
    if not eval_result:
        return ""

    lines = ["## 📊 Evaluation Results\n"]
    em = eval_result.get("exact_match", False)
    ex = eval_result.get("execution_accuracy", False)
    valid = eval_result.get("valid_sql", True)
    halluc = eval_result.get("has_hallucination", False)

    lines.append(f"| Metric | Result |")
    lines.append(f"|--------|--------|")
    lines.append(f"| Exact Match | {'✅ Yes' if em else '❌ No'} |")
    lines.append(f"| Execution Accuracy | {'✅ Yes' if ex else '❌ No'} |")
    lines.append(f"| Valid SQL | {'✅ Yes' if valid else '❌ No'} |")
    lines.append(f"| Schema Hallucination | {'❌ Yes' if halluc else '✅ No'} |")

    return "\n".join(lines)


# ── Metrics Dashboard ─────────────────────────────────────────

def generate_metrics_charts(db_id, num_examples):
    """Generate sample metrics visualizations."""
    # This runs the pipeline on example questions and generates charts
    examples = get_example_questions()
    db_examples = examples.get(db_id, [])[:int(num_examples)]

    if not db_examples:
        return None, None, "No example questions available for this database."

    db_path = os.path.join(DB_DIR, f"{db_id}.db")
    schema = get_schema(db_id)

    results_by_condition = {"Clean": [], "Noisy (Medium)": [], "Oracle": []}

    for ex in db_examples:
        question = ex["question"]
        gold_tables = ex.get("gold_tables", [])
        gold_columns = ex.get("gold_columns", [])
        ref_sql = ex.get("reference_sql", "")

        for condition, mode, noise in [
            ("Clean", "Clean", []),
            ("Noisy (Medium)", "Noisy", ["irrelevant_injection", "near_match_distractors"]),
            ("Oracle", "Oracle", []),
        ]:
            try:
                out = run_pipeline(
                    question, db_id, mode, noise, "medium",
                    json.dumps(gold_tables), json.dumps(gold_columns), ref_sql,
                )
                _, _, sql_disp, verify_disp, _, _, result_df, eval_disp = out
                results_by_condition[condition].append({
                    "valid": "PASS" in verify_disp or "✅" in verify_disp,
                    "has_result": result_df is not None,
                })
            except Exception:
                results_by_condition[condition].append({"valid": False, "has_result": False})

    # Build charts
    conditions = list(results_by_condition.keys())
    valid_rates = []
    success_rates = []
    for c in conditions:
        vals = results_by_condition[c]
        if vals:
            valid_rates.append(sum(1 for v in vals if v["valid"]) / len(vals) * 100)
            success_rates.append(sum(1 for v in vals if v["has_result"]) / len(vals) * 100)
        else:
            valid_rates.append(0)
            success_rates.append(0)

    # Bar chart: Valid SQL rate by condition
    fig1 = go.Figure(data=[
        go.Bar(name="Valid SQL Rate", x=conditions, y=valid_rates,
               marker_color=["#4CAF50", "#FF5722", "#2196F3"]),
    ])
    fig1.update_layout(
        title="Valid SQL Rate by Context Condition",
        yaxis_title="Rate (%)", yaxis_range=[0, 100],
        template="plotly_white", height=350,
    )

    # Bar chart: Execution success rate
    fig2 = go.Figure(data=[
        go.Bar(name="Execution Success", x=conditions, y=success_rates,
               marker_color=["#4CAF50", "#FF5722", "#2196F3"]),
    ])
    fig2.update_layout(
        title="Execution Success Rate by Context Condition",
        yaxis_title="Rate (%)", yaxis_range=[0, 100],
        template="plotly_white", height=350,
    )

    summary = f"Evaluated {len(db_examples)} examples across 3 conditions."
    return fig1, fig2, summary


# ── Database Schema Viewer ────────────────────────────────────

def view_database_schema(db_id):
    """Display the full schema of a database."""
    if not db_id:
        return "Select a database."
    schema = get_schema(db_id)
    return format_schema_for_display(schema)


def get_example_list(db_id):
    """Get list of example questions for dropdown."""
    examples = get_example_questions()
    db_examples = examples.get(db_id, [])
    return [f"{i+1}. {ex['question'][:80]}..." for i, ex in enumerate(db_examples)]


# ── Build Gradio UI ───────────────────────────────────────────

def create_demo():
    """Create the full Gradio demo application."""
    available_dbs = get_available_databases()
    default_db = available_dbs[0] if available_dbs else ""

    noise_type_choices = [
        "irrelevant_injection",
        "near_match_distractors",
        "required_element_omission",
        "misleading_descriptions",
        "stale_metadata",
        "value_distractors",
        "duplication_ordering",
    ]

    with gr.Blocks(
        title="Noise-Aware Text-to-SQL Demo",
    ) as demo:
        gr.Markdown(
            "# 🔍 Noise-Aware Text-to-SQL\n"
            "*Demonstrating how schema noise affects SQL generation in small language models*",
            elem_classes=["main-title"],
        )
        gr.Markdown(
            f"**Generator Backend:** {GENERATOR_BACKEND} &nbsp;|&nbsp; "
            f"**Available Databases:** {', '.join(available_dbs) if available_dbs else 'None — run sample_databases.py first'}"
        )

        with gr.Tabs() as tabs:
            # ═══════════════════════════════════════════════
            # TAB 1: Single Query Pipeline
            # ═══════════════════════════════════════════════
            with gr.Tab("🔬 Single Query", id="single"):
                with gr.Row():
                    # ── Left Panel: Inputs ──
                    with gr.Column(scale=2):
                        gr.Markdown("### 📝 Query Input")
                        question_input = gr.Textbox(
                            label="Natural Language Question",
                            placeholder="e.g., Which five products had the highest total sales?",
                            lines=2,
                        )

                        with gr.Row():
                            db_selector = gr.Dropdown(
                                choices=available_dbs,
                                value=default_db,
                                label="🗄️ Database",
                                interactive=True,
                            )
                            context_mode = gr.Radio(
                                choices=["Clean", "Noisy", "Oracle"],
                                value="Clean",
                                label="📋 Context Mode",
                            )

                        gr.Markdown("### 🎛️ Noise Control Panel")
                        noise_types = gr.CheckboxGroup(
                            choices=noise_type_choices,
                            label="Noise Types (for Noisy mode)",
                            value=["irrelevant_injection", "near_match_distractors"],
                        )
                        severity = gr.Radio(
                            choices=["low", "medium", "high"],
                            value="medium",
                            label="Severity",
                        )

                        gr.Markdown("### 🎯 Gold Standard (Optional)")
                        with gr.Row():
                            gold_tables = gr.Textbox(
                                label="Gold Tables (JSON list)",
                                placeholder='["products", "orders"]',
                                value="[]",
                            )
                            gold_columns = gr.Textbox(
                                label="Gold Columns (JSON list)",
                                placeholder='["product_id", "name"]',
                                value="[]",
                            )
                        reference_sql = gr.Textbox(
                            label="Reference SQL (for evaluation)",
                            placeholder="SELECT ...",
                            lines=2,
                        )

                        gr.Markdown("### 📚 Example Questions")
                        example_dropdown = gr.Dropdown(
                            choices=get_example_list(default_db),
                            label="Load an example",
                            interactive=True,
                        )
                        load_btn = gr.Button("📥 Load Example", variant="secondary")

                        generate_btn = gr.Button(
                            "🚀 Generate SQL", variant="primary", size="lg",
                        )

                    # ── Right Panel: Outputs ──
                    with gr.Column(scale=3):
                        context_label = gr.Markdown("### Context Mode")

                        with gr.Tabs():
                            with gr.Tab("📋 Schema Context"):
                                schema_display = gr.Markdown(
                                    "Press **Generate SQL** to see the schema context.",
                                )

                            with gr.Tab("🎛️ Noise Details"):
                                noise_display = gr.Markdown("No noise applied.")

                        gr.Markdown("---")
                        gr.Markdown("### 💻 Generated SQL")
                        sql_display = gr.Markdown("*Waiting for query...*")

                        gr.Markdown("### ✅ Verification Results")
                        verify_display = gr.Markdown("*Waiting for query...*")

                        gr.Markdown("### 📊 Query Results")
                        results_display = gr.Markdown("*Waiting for query...*")

                        gr.Markdown("### 📈 Evaluation")
                        eval_display = gr.Markdown("")

                # ── Event handlers ──
                def on_db_change(db_id):
                    examples = get_example_list(db_id)
                    return gr.update(choices=examples, value=None)

                db_selector.change(
                    fn=on_db_change,
                    inputs=[db_selector],
                    outputs=[example_dropdown],
                )

                def on_load_example(db_id, example_str):
                    if not example_str:
                        return "", "[]", "[]", ""
                    idx = int(example_str.split(".")[0]) - 1
                    return load_example(db_id, idx)

                load_btn.click(
                    fn=on_load_example,
                    inputs=[db_selector, example_dropdown],
                    outputs=[question_input, gold_tables, gold_columns, reference_sql],
                )

                def on_generate(question, db_id, mode, ntypes, sev,
                                gt, gc, ref_sql):
                    out = run_pipeline(
                        question, db_id, mode, ntypes, sev, gt, gc, ref_sql,
                    )
                    label, schema, sql, verify, noise, results, _, eval_r = out
                    return label, schema, sql, verify, noise, results, eval_r

                generate_btn.click(
                    fn=on_generate,
                    inputs=[
                        question_input, db_selector, context_mode,
                        noise_types, severity,
                        gold_tables, gold_columns, reference_sql,
                    ],
                    outputs=[
                        context_label, schema_display, sql_display,
                        verify_display, noise_display, results_display,
                        eval_display,
                    ],
                )

            # ═══════════════════════════════════════════════
            # TAB 2: Side-by-Side Comparison
            # ═══════════════════════════════════════════════
            with gr.Tab("⚖️ Side-by-Side Comparison", id="compare"):
                gr.Markdown(
                    "### Compare the same question under Clean, Noisy, and Oracle conditions\n"
                    "This demonstrates how schema noise affects SQL generation quality."
                )

                with gr.Row():
                    cmp_question = gr.Textbox(
                        label="Question",
                        placeholder="e.g., How many orders were placed last month?",
                        lines=2,
                        scale=3,
                    )
                    cmp_db = gr.Dropdown(
                        choices=available_dbs, value=default_db,
                        label="Database", scale=1,
                    )

                with gr.Row():
                    cmp_noise = gr.CheckboxGroup(
                        choices=noise_type_choices,
                        value=["irrelevant_injection", "near_match_distractors"],
                        label="Noise Types for 'Noisy' condition",
                    )
                    cmp_severity = gr.Radio(
                        choices=["low", "medium", "high"],
                        value="medium", label="Severity",
                    )

                with gr.Row():
                    cmp_gold_tables = gr.Textbox(
                        label="Gold Tables", value="[]",
                    )
                    cmp_gold_columns = gr.Textbox(
                        label="Gold Columns", value="[]",
                    )
                    cmp_ref_sql = gr.Textbox(
                        label="Reference SQL", value="",
                    )

                cmp_btn = gr.Button("⚖️ Run Comparison", variant="primary", size="lg")
                comparison_output = gr.Markdown("*Press Run Comparison to see results.*")

                cmp_btn.click(
                    fn=run_comparison,
                    inputs=[
                        cmp_question, cmp_db, cmp_noise, cmp_severity,
                        cmp_gold_tables, cmp_gold_columns, cmp_ref_sql,
                    ],
                    outputs=[comparison_output],
                )

            # ═══════════════════════════════════════════════
            # TAB 3: Database Explorer
            # ═══════════════════════════════════════════════
            with gr.Tab("🗄️ Database Explorer", id="explorer"):
                gr.Markdown("### Browse available databases and their schemas")

                with gr.Row():
                    explorer_db = gr.Dropdown(
                        choices=available_dbs, value=default_db,
                        label="Select Database", scale=1,
                    )
                    explore_btn = gr.Button("🔍 View Schema", variant="secondary")

                schema_viewer = gr.Markdown("Select a database and click View Schema.")

                explore_btn.click(
                    fn=view_database_schema,
                    inputs=[explorer_db],
                    outputs=[schema_viewer],
                )

            # ═══════════════════════════════════════════════
            # TAB 4: Metrics Dashboard
            # ═══════════════════════════════════════════════
            with gr.Tab("📈 Metrics Dashboard", id="metrics"):
                gr.Markdown(
                    "### Aggregate Performance Metrics\n"
                    "Run the pipeline across multiple example questions and visualize the results."
                )

                with gr.Row():
                    metrics_db = gr.Dropdown(
                        choices=available_dbs, value=default_db,
                        label="Database",
                    )
                    num_examples = gr.Slider(
                        minimum=1, maximum=10, value=5, step=1,
                        label="Number of Examples",
                    )
                    metrics_btn = gr.Button(
                        "📊 Generate Metrics", variant="primary",
                    )

                metrics_summary = gr.Markdown("")
                with gr.Row():
                    chart1 = gr.Plot(label="Valid SQL Rate")
                    chart2 = gr.Plot(label="Execution Success")

                metrics_btn.click(
                    fn=generate_metrics_charts,
                    inputs=[metrics_db, num_examples],
                    outputs=[chart1, chart2, metrics_summary],
                )

            # ═══════════════════════════════════════════════
            # TAB 5: Noise Taxonomy Reference
            # ═══════════════════════════════════════════════
            with gr.Tab("📖 Noise Taxonomy", id="taxonomy"):
                gr.Markdown("""
# Schema Noise Taxonomy

This project investigates 7 types of schema retrieval noise at 3 severity levels.

## Noise Types

| Type | Description | What It Tests |
|------|-------------|---------------|
| **Irrelevant Injection** | Add unrelated tables/columns to the context | Resistance to distraction |
| **Near-Match Distractors** | Add similarly named fields (e.g., `created_at` vs `order_date`) | Fine-grained disambiguation |
| **Required-Element Omission** | Remove a required table, column, or join | Missing-evidence recognition |
| **Misleading Descriptions** | Attach inaccurate descriptions to real fields | Structure vs. documentation priority |
| **Stale Metadata** | Include outdated names or conflicting schema notes | Inconsistent documentation handling |
| **Value Distractors** | Provide example values from the wrong column | Value grounding and literal selection |
| **Duplication & Ordering** | Repeat entries or place distractors before relevant data | Context layout sensitivity |

## Severity Levels

| Level | Description |
|-------|-------------|
| **Low** | 1-2 distractors, minor naming similarity |
| **Medium** | 3-5 distractors, moderate overlap, one missing element |
| **High** | 6+ distractors, very similar names, multiple omissions |

## Why This Matters

In real-world systems, a schema retriever selects relevant database elements for each question.
This retrieval is imperfect — it may:
- Include irrelevant tables that distract the model
- Miss required columns needed for correct joins
- Return similarly named fields that confuse disambiguation
- Provide outdated or inaccurate metadata

Understanding how models handle these conditions is essential for building reliable NL-to-SQL systems.
""")

        return demo


# ── Entry Point ───────────────────────────────────────────────

if __name__ == "__main__":
    demo = create_demo()
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        show_error=True,
        theme=gr.themes.Soft(
            primary_hue="blue",
            secondary_hue="orange",
            neutral_hue="gray",
        ),
        css="""
        .main-title { text-align: center; margin-bottom: 0; }
        .subtitle { text-align: center; color: #666; margin-top: 0; }
        .noise-panel { border: 2px solid #FF5722; border-radius: 8px; padding: 10px; }
        .result-pass { color: #4CAF50; font-weight: bold; }
        .result-fail { color: #f44336; font-weight: bold; }
        """,
    )
