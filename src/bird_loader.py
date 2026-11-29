"""
BIRD Dataset Loader & Integrator for Noise-Aware Text-to-SQL.

Downloads the BIRD-SQL benchmark from HuggingFace Hub and integrates it
into the project's canonical format.  BIRD provides:
  - 12,751 NL-to-SQL examples
  - 95 real-world databases (SQLite) with naturally imperfect schemas
  - Difficulty labels (simple, moderate, challenging)

Usage:
    python -m src.bird_loader            # download & prepare
    python -m src.bird_loader --stats    # print dataset statistics
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import zipfile
from typing import Any, Dict, List, Optional

from src.schema_normalizer import extract_schema, enrich_schema_with_samples

# ── Paths ───────────────────────────────────────────────────────
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
BIRD_DIR = os.path.join(DATA_DIR, "bird")
BIRD_TRAIN_JSON = os.path.join(BIRD_DIR, "train", "train.json")
BIRD_DEV_JSON = os.path.join(BIRD_DIR, "dev", "dev.json")
BIRD_TRAIN_DBS = os.path.join(BIRD_DIR, "train", "train_databases")
BIRD_DEV_DBS = os.path.join(BIRD_DIR, "dev", "dev_databases")


def download_bird(target_dir: str | None = None) -> str:
    """Download the official BIRD-SQL dev benchmark (dev.json + 11 SQLite DBs).

    Downloads from the official BIRD OSS bucket:
    https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip
    """
    target_dir = target_dir or BIRD_DIR
    os.makedirs(target_dir, exist_ok=True)

    dev_dir = os.path.join(target_dir, "dev")
    if os.path.exists(BIRD_DEV_JSON) and os.path.isdir(BIRD_DEV_DBS):
        print(f"BIRD dev split already exists at {dev_dir}")
        return dev_dir

    url = "https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip"
    zip_path = os.path.join(target_dir, "bird_dev.zip")

    print(f"Downloading official BIRD dev split from {url} (~330 MB)...")
    import requests
    from tqdm import tqdm

    resp = requests.get(url, stream=True, timeout=60)
    resp.raise_for_status()
    total = int(resp.headers.get("content-length", 0))
    with open(zip_path, "wb") as f, tqdm(total=total, unit="B", unit_scale=True, desc="bird_dev.zip") as pbar:
        for chunk in resp.iter_content(chunk_size=1024 * 1024):
            if chunk:
                f.write(chunk)
                pbar.update(len(chunk))

    print("Extracting BIRD dev.zip...")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)

    # Inside dev.zip, files are under dev_20240627/ or dev/
    for candidate in os.listdir(target_dir):
        cand_path = os.path.join(target_dir, candidate)
        if os.path.isdir(cand_path) and candidate.startswith("dev") and candidate != "dev":
            if os.path.exists(dev_dir):
                shutil.rmtree(dev_dir)
            os.rename(cand_path, dev_dir)
            break

    # Extract nested dev_databases.zip if present
    nested_zip = os.path.join(dev_dir, "dev_databases.zip")
    if os.path.exists(nested_zip):
        print("Extracting nested dev_databases.zip...")
        with zipfile.ZipFile(nested_zip, "r") as zf:
            zf.extractall(dev_dir)
        os.remove(nested_zip)

    if os.path.exists(zip_path):
        os.remove(zip_path)

    print(f"BIRD dev split ready at {dev_dir}")
    return dev_dir


def _download_bird_manual(target_dir: str):
    """Fallback: download BIRD from the official Google Drive link or mirror."""
    import urllib.request

    dev_dir = os.path.join(target_dir, "dev")
    os.makedirs(dev_dir, exist_ok=True)

    # Try a known HF raw URL for the dev.json
    urls_to_try = [
        "https://huggingface.co/datasets/NESPED-GEN/bird-sql/resolve/main/dev/dev.json",
        "https://huggingface.co/datasets/Li/bird-sql/resolve/main/dev/dev.json",
    ]
    for url in urls_to_try:
        try:
            json_dest = os.path.join(dev_dir, "dev.json")
            urllib.request.urlretrieve(url, json_dest)
            print(f"  Downloaded dev.json from {url}")
            return
        except Exception:
            continue
    print("  Could not download BIRD automatically. Please download manually.")
    print("  Visit: https://bird-bench.github.io/ and place files in:", dev_dir)


def find_bird_databases() -> Dict[str, str]:
    """Find all SQLite database files in the BIRD dataset directory."""
    db_map: Dict[str, str] = {}

    for search_dir in [BIRD_DEV_DBS, BIRD_TRAIN_DBS]:
        if not os.path.isdir(search_dir):
            continue
        for entry in os.listdir(search_dir):
            entry_path = os.path.join(search_dir, entry)
            if os.path.isdir(entry_path):
                # BIRD stores each DB in its own subfolder
                for f in os.listdir(entry_path):
                    if f.endswith(".sqlite") or f.endswith(".db"):
                        db_map[entry] = os.path.join(entry_path, f)
                        break

    # Also check the main data/databases dir for our sample DBs
    sample_db_dir = os.path.join(DATA_DIR, "databases")
    if os.path.isdir(sample_db_dir):
        for f in os.listdir(sample_db_dir):
            if f.endswith(".db"):
                name = f.replace(".db", "")
                if name not in db_map:
                    db_map[name] = os.path.join(sample_db_dir, f)

    return db_map


def load_bird_examples(split: str = "dev", limit: int | None = None) -> List[Dict[str, Any]]:
    """Load BIRD examples and convert to our canonical format.

    Each returned example has:
      - question, db_id, reference_sql, difficulty
      - gold_tables, gold_columns (extracted from reference SQL)
      - evidence (BIRD's external knowledge hint)
    """
    if split == "dev":
        json_path = BIRD_DEV_JSON
    else:
        json_path = BIRD_TRAIN_JSON

    if not os.path.exists(json_path):
        print(f"BIRD {split} JSON not found at {json_path}. Run download first.")
        return []

    with open(json_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    db_map = find_bird_databases()
    examples: List[Dict[str, Any]] = []

    for item in raw:
        db_id = item.get("db_id", "")
        ref_sql = item.get("SQL", item.get("sql", ""))
        question = item.get("question", "")
        evidence = item.get("evidence", "")
        difficulty = item.get("difficulty", "unknown")

        # Extract gold tables and columns from reference SQL
        gold_tables = _extract_tables_from_sql(ref_sql)
        gold_columns = _extract_columns_from_sql(ref_sql)

        # Validate that the DB exists
        db_path = db_map.get(db_id, "")

        examples.append({
            "question": question,
            "db_id": db_id,
            "db_path": db_path,
            "reference_sql": ref_sql.strip().rstrip(";") + ";" if ref_sql.strip() else "",
            "gold_tables": gold_tables,
            "gold_columns": gold_columns,
            "difficulty": difficulty,
            "evidence": evidence,
            "source": "bird",
        })

        if limit and len(examples) >= limit:
            break

    return examples


def _extract_tables_from_sql(sql: str) -> List[str]:
    """Extract table names from SQL using regex (best-effort)."""
    if not sql:
        return []
    import re
    # FROM and JOIN clauses
    tables = set()
    for m in re.finditer(r"\bFROM\s+(\w+)", sql, re.I):
        tables.add(m.group(1))
    for m in re.finditer(r"\bJOIN\s+(\w+)", sql, re.I):
        tables.add(m.group(1))
    # Remove SQL keywords that might be captured
    keywords = {"select", "where", "group", "order", "having", "limit", "as",
                "on", "and", "or", "not", "in", "between", "like", "is",
                "null", "case", "when", "then", "else", "end", "distinct",
                "count", "sum", "avg", "max", "min", "cast", "exists",
                "union", "all", "asc", "desc", "inner", "outer", "left",
                "right", "cross", "natural", "full"}
    return sorted(t for t in tables if t.lower() not in keywords)


def _extract_columns_from_sql(sql: str) -> List[str]:
    """Extract column references from SQL using regex (best-effort)."""
    if not sql:
        return []
    import re
    cols = set()
    # table.column references
    for m in re.finditer(r"(\w+)\.(\w+)", sql):
        cols.add(m.group(2))
    # Standalone column names after SELECT, WHERE, ON, BY, HAVING (heuristic)
    for m in re.finditer(r"\b(?:SELECT|WHERE|ON|BY|HAVING|AND|OR|SET)\s+(\w+)", sql, re.I):
        word = m.group(1)
        if word.lower() not in {"from", "join", "where", "and", "or", "not",
                                 "in", "between", "like", "is", "null", "as",
                                 "distinct", "count", "sum", "avg", "max", "min",
                                 "case", "when", "then", "else", "end", "all",
                                 "exists", "select", "group", "order", "having", "limit"}:
            cols.add(word)
    return sorted(cols)


def get_bird_db_path(db_id: str) -> str:
    """Get the SQLite path for a BIRD database by its db_id."""
    db_map = find_bird_databases()
    return db_map.get(db_id, "")


def get_bird_example_questions(db_id: str | None = None, limit: int = 10) -> List[Dict[str, Any]]:
    """Get example questions for the demo, optionally filtered by database."""
    examples = load_bird_examples("dev", limit=200)
    if db_id:
        examples = [e for e in examples if e["db_id"] == db_id]
    # Pick a diverse sample
    seen_dbs = set()
    diverse: List[Dict[str, Any]] = []
    for ex in examples:
        if len(diverse) >= limit:
            break
        if not db_id and ex["db_id"] in seen_dbs and len(diverse) > 3:
            continue
        seen_dbs.add(ex["db_id"])
        diverse.append(ex)
    return diverse


def print_bird_stats():
    """Print statistics about the loaded BIRD dataset."""
    examples = load_bird_examples("dev")
    if not examples:
        print("No BIRD examples loaded.")
        return

    db_map = find_bird_databases()
    db_counts: Dict[str, int] = {}
    diff_counts: Dict[str, int] = {}
    valid_dbs = 0
    for ex in examples:
        db_counts[ex["db_id"]] = db_counts.get(ex["db_id"], 0) + 1
        diff_counts[ex["difficulty"]] = diff_counts.get(ex["difficulty"], 0) + 1
        if ex["db_path"] and os.path.exists(ex["db_path"]):
            valid_dbs += 1

    print(f"\n{'='*60}")
    print(f"BIRD Dataset Statistics (dev split)")
    print(f"{'='*60}")
    print(f"Total examples:     {len(examples)}")
    print(f"Unique databases:   {len(db_counts)}")
    print(f"DBs with files:     {valid_dbs} / {len(examples)}")
    print(f"\nDifficulty distribution:")
    for d, c in sorted(diff_counts.items()):
        print(f"  {d:15s}: {c:4d} ({c/len(examples)*100:.1f}%)")
    print(f"\nDatabases (top 15 by example count):")
    for db, c in sorted(db_counts.items(), key=lambda x: -x[1])[:15]:
        has_file = "✓" if db in db_map else "✗"
        print(f"  [{has_file}] {db:30s}: {c:4d} examples")


def copy_bird_dbs_to_data_dir(db_ids: List[str] | None = None, limit: int = 5):
    """Copy selected BIRD databases to data/databases/ for the demo.

    This makes BIRD databases available alongside our sample databases
    so the Gradio demo can discover them all.
    """
    db_map = find_bird_databases()
    target_dir = os.path.join(DATA_DIR, "databases")
    os.makedirs(target_dir, exist_ok=True)

    if db_ids is None:
        # Pick the databases with the most examples
        examples = load_bird_examples("dev")
        counts: Dict[str, int] = {}
        for ex in examples:
            counts[ex["db_id"]] = counts.get(ex["db_id"], 0) + 1
        db_ids = [db for db, _ in sorted(counts.items(), key=lambda x: -x[1])[:limit]]

    copied = []
    for db_id in db_ids:
        src = db_map.get(db_id)
        if not src or not os.path.exists(src):
            print(f"  ✗ {db_id}: source not found")
            continue
        dest = os.path.join(target_dir, f"{db_id}.db")
        if os.path.exists(dest):
            print(f"  ⊘ {db_id}: already exists")
            copied.append(db_id)
            continue
        shutil.copy2(src, dest)
        print(f"  ✓ {db_id}: copied to {dest}")
        copied.append(db_id)

    return copied


def prepare_bird_benchmark_examples(db_ids: List[str] | None = None,
                                     per_db: int = 5) -> List[Dict[str, Any]]:
    """Prepare a curated set of BIRD examples for benchmarking.

    Selects examples that:
      - Come from databases we have SQLite files for
      - Span easy/medium/hard difficulty
      - Have valid reference SQL that actually executes
    """
    all_examples = load_bird_examples("dev")
    db_map = find_bird_databases()

    if db_ids:
        valid_dbs = set(db_ids)
    else:
        valid_dbs = set(db_map.keys())

    # Filter to examples with valid DBs
    valid = [ex for ex in all_examples
             if ex["db_id"] in valid_dbs and ex["db_path"] and os.path.exists(ex["db_path"])]

    # Group by database
    by_db: Dict[str, List[dict]] = {}
    for ex in valid:
        by_db.setdefault(ex["db_id"], []).append(ex)

    # Pick diverse examples per database
    selected: List[Dict[str, Any]] = []
    for db_id, exs in sorted(by_db.items()):
        # Prioritize variety in difficulty
        by_diff: Dict[str, List[dict]] = {}
        for ex in exs:
            by_diff.setdefault(ex["difficulty"], []).append(ex)

        count = 0
        for diff in ["simple", "moderate", "challenging", "unknown"]:
            for ex in by_diff.get(diff, []):
                if count >= per_db:
                    break
                # Validate reference SQL executes
                if ex["db_path"] and ex["reference_sql"]:
                    try:
                        conn = sqlite3.connect(f"file:{ex['db_path']}?mode=ro", uri=True)
                        conn.cursor().execute(ex["reference_sql"])
                        conn.close()
                        selected.append(ex)
                        count += 1
                    except Exception:
                        continue

    return selected


if __name__ == "__main__":
    import sys
    if "--stats" in sys.argv:
        print_bird_stats()
    elif "--copy" in sys.argv:
        print("Copying top BIRD databases to data/databases/...")
        copy_bird_dbs_to_data_dir(limit=5)
    else:
        print("Step 1: Download BIRD dev split...")
        download_bird()
        print("\nStep 2: Show statistics...")
        print_bird_stats()
        print("\nStep 3: Copy top databases for demo...")
        copy_bird_dbs_to_data_dir(limit=5)
        print("\nDone! Run the demo with: python demo/app.py")
