"""
Evaluation Engine for Noise-Aware Text-to-SQL.

Computes EM, EX, Valid SQL Rate, Hallucination Rate, Abstention P/R/F1,
Coverage, Selective Accuracy, Robustness Retention, and per-noise/severity breakdowns.
"""
from __future__ import annotations

import os, re, sqlite3
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from src.schema_normalizer import extract_schema
from src.sql_verifier import SQLVerifier


def _norm(sql: str | None) -> str:
    if not sql:
        return ""
    s = sql.strip().rstrip(";").lower()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*,\s*", ", ", s)
    return s


def _run(sql: str, db_path: str, timeout: float = 5.0):
    if not sql or not os.path.exists(db_path):
        return False, None, "missing"
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=timeout)
        rows = conn.cursor().execute(sql).fetchall()
        conn.close()
        return True, [tuple(round(v, 4) if isinstance(v, float) else v for v in r) for r in rows], None
    except Exception as e:
        return False, None, str(e)


class Evaluator:
    def __init__(self, dialect: str = "sqlite"):
        self.verifier = SQLVerifier(dialect=dialect)
        self._sc: Dict[str, dict] = {}

    def _schema(self, db_path):
        if db_path not in self._sc:
            self._sc[db_path] = extract_schema(db_path)
        return self._sc[db_path]

    def exact_match(self, pred, ref):
        return bool(pred and ref and _norm(pred) == _norm(ref))

    def execution_accuracy(self, pred, ref, db_path):
        if not pred or not ref:
            return False
        ok1, r1, _ = _run(pred, db_path)
        ok2, r2, _ = _run(ref, db_path)
        if not ok1 or not ok2 or r1 is None or r2 is None:
            return False
        if r1 == r2:
            return True
        if "order by" not in ref.lower():
            return sorted(map(str, r1)) == sorted(map(str, r2))
        return False

    def check_schema_hallucination(self, sql, true_schema):
        r = self.verifier._check_identifiers(sql, true_schema)
        inv = r.get("invalid", [])
        return {"has_hallucination": r.get("status") != "PASS" or len(inv) > 0,
                "invalid_identifiers": inv}

    def evaluate_single(self, prediction, reference, db_path):
        pred_sql = prediction.get("sql")
        abstained = bool(prediction.get("abstained", pred_sql is None))
        ref_sql = reference.get("sql", "")
        is_ans = bool(reference.get("is_answerable", True))

        if abstained or not pred_sql:
            return {"abstained": True, "is_answerable": is_ans,
                    "appropriate_abstention": not is_ans,
                    "exact_match": False, "execution_accuracy": False,
                    "valid_sql": False, "has_hallucination": False,
                    "invalid_identifiers": [],
                    "error_category": None if not is_ans else "unnecessary_abstention"}

        ts = self._schema(db_path)
        v = self.verifier.verify(pred_sql, ts, db_path)
        ly = v.get("layers", {})
        valid = ly.get("parsing", {}).get("status") == "PASS" and ly.get("safety", {}).get("status") == "PASS"
        halluc = ly.get("identifiers", {}).get("status") != "PASS"
        inv = ly.get("identifiers", {}).get("invalid", [])
        em = self.exact_match(pred_sql, ref_sql) if is_ans else False
        ex = self.execution_accuracy(pred_sql, ref_sql, db_path) if is_ans else False

        err = None
        if not is_ans:
            err = "failure_to_abstain"
        elif not ex:
            if not valid:
                err = "syntax_error"
            elif halluc:
                err = "hallucinated_identifier"
            elif ly.get("execution", {}).get("status") == "FAIL":
                err = "execution_error"
            else:
                err = "semantic_mismatch"

        return {"abstained": False, "is_answerable": is_ans,
                "appropriate_abstention": False,
                "exact_match": em, "execution_accuracy": ex,
                "valid_sql": valid, "has_hallucination": halluc,
                "invalid_identifiers": inv,
                "verification_status": v.get("overall_status"),
                "error_category": err}

    def evaluate_abstention(self, preds, refs):
        tp = fp = fn = att = att_ok = 0
        for p, r in zip(preds, refs):
            ab = bool(p.get("abstained", p.get("sql") is None))
            should = not bool(r.get("is_answerable", True))
            if ab and should: tp += 1
            elif ab and not should: fp += 1
            elif not ab and should: fn += 1
            if not ab:
                att += 1
                if p.get("_ex"): att_ok += 1
        n = len(preds) or 1
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        return {"abstention_precision": round(prec, 4), "abstention_recall": round(rec, 4),
                "abstention_f1": round(f1, 4), "coverage": round(att / n, 4),
                "selective_accuracy": round(att_ok / att, 4) if att else 0.0}

    def compute_robustness_retention(self, clean_acc, noisy_acc):
        return round(noisy_acc / clean_acc, 4) if clean_acc > 0 else 0.0

    def evaluate_batch(self, preds, refs, db_paths):
        if not preds:
            return {"total": 0}
        items = []
        enriched = []
        errs: Dict[str, int] = defaultdict(int)
        for p, r in zip(preds, refs):
            db_id = r.get("db_id", p.get("db_id", ""))
            db_path = r.get("db_path") or db_paths.get(db_id, "")
            res = self.evaluate_single(p, r, db_path)
            res["noise_type"] = r.get("noise_type", "clean")
            res["severity"] = r.get("severity", "none")
            items.append(res)
            pc = dict(p); pc["_ex"] = res["execution_accuracy"]; enriched.append(pc)
            if res["error_category"]:
                errs[res["error_category"]] += 1

        n = len(items)
        ans = [x for x in items if x["is_answerable"]]
        na = len(ans) or 1
        att = [x for x in items if not x["abstained"]]
        natt = len(att) or 1

        per_noise = self._by_noise(items)
        per_sev: Dict[str, dict] = {}
        for sev, grp in self._group(items, "severity").items():
            a2 = [x for x in grp if x["is_answerable"]]
            t2 = [x for x in grp if not x["abstained"]]
            per_sev[sev] = {"count": len(grp),
                            "execution_accuracy": round(sum(1 for x in a2 if x["execution_accuracy"]) / max(1, len(a2)), 4),
                            "hallucination_rate": round(sum(1 for x in t2 if x["has_hallucination"]) / max(1, len(t2)), 4),
                            "coverage": round(len(t2) / len(grp), 4)}

        abs_m = self.evaluate_abstention(enriched, refs)
        return {"total": n,
                "exact_match": round(sum(1 for x in ans if x["exact_match"]) / na, 4),
                "execution_accuracy": round(sum(1 for x in ans if x["execution_accuracy"]) / na, 4),
                "valid_sql_rate": round(sum(1 for x in att if x["valid_sql"]) / natt, 4),
                "schema_hallucination_rate": round(sum(1 for x in att if x["has_hallucination"]) / natt, 4),
                **abs_m, "per_noise_type": per_noise, "per_severity": per_sev,
                "error_breakdown": dict(errs)}

    def _group(self, items, key):
        g: Dict[str, list] = defaultdict(list)
        for x in items:
            g[x.get(key, "unknown")].append(x)
        return g

    def _by_noise(self, items):
        out = {}
        for nt, grp in self._group(items, "noise_type").items():
            a = [x for x in grp if x["is_answerable"]]
            t = [x for x in grp if not x["abstained"]]
            out[nt] = {"count": len(grp),
                       "execution_accuracy": round(sum(1 for x in a if x["execution_accuracy"]) / max(1, len(a)), 4),
                       "exact_match": round(sum(1 for x in a if x["exact_match"]) / max(1, len(a)), 4),
                       "valid_sql_rate": round(sum(1 for x in t if x["valid_sql"]) / max(1, len(t)), 4),
                       "hallucination_rate": round(sum(1 for x in t if x["has_hallucination"]) / max(1, len(t)), 4),
                       "abstention_rate": round(sum(1 for x in grp if x["abstained"]) / max(1, len(grp)), 4)}
        return out

    def generate_report(self, results):
        lines = ["# Evaluation Report\n",
                 f"- **Total:** {results.get('total', 0)}",
                 f"- **Execution Accuracy:** {results.get('execution_accuracy', 0):.1%}",
                 f"- **Exact Match:** {results.get('exact_match', 0):.1%}",
                 f"- **Valid SQL:** {results.get('valid_sql_rate', 0):.1%}",
                 f"- **Hallucination Rate:** {results.get('schema_hallucination_rate', 0):.1%}",
                 f"- **Coverage:** {results.get('coverage', 0):.1%}",
                 f"- **Abstention F1:** {results.get('abstention_f1', 0):.1%}\n"]
        pn = results.get("per_noise_type", {})
        if pn:
            lines += ["## By Noise Type\n",
                      "| Type | Count | EX | Halluc | Abstain |",
                      "|---|---:|---:|---:|---:|"]
            for k, m in pn.items():
                lines.append(f"| {k} | {m['count']} | {m['execution_accuracy']:.1%} | "
                             f"{m['hallucination_rate']:.1%} | {m['abstention_rate']:.1%} |")
        return "\n".join(lines)
