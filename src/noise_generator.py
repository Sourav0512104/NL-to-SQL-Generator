"""
Controlled Schema Noise Generator for Noise-Aware Text-to-SQL.

Supports 7 distinct noise categories across 3 severity levels (low, medium, high):
  1. irrelevant_injection     – add unrelated tables/columns
  2. near_match_distractors   – add similarly named fields alongside real fields
  3. required_element_omission – omit required tables, columns, or foreign keys
  4. misleading_descriptions  – attach inaccurate/contradictory column descriptions
  5. stale_metadata           – inject deprecated/conflicting naming notes
  6. value_distractors        – attach sample values sourced from wrong columns
  7. duplication_ordering     – repeat schema entries and move distractors to front
"""

from __future__ import annotations

import copy
import os
import random
from typing import Any, Dict, List, Optional, Tuple

import yaml

# Realistic pools of irrelevant schema elements
_FAKE_TABLES: List[Dict[str, Any]] = [
    {
        "name": "weather_stations",
        "description": "Regional meteorological station readings",
        "columns": [
            {"name": "station_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Station identifier"},
            {"name": "region_code", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Geographic zone"},
            {"name": "avg_temp_c", "type": "REAL", "primary_key": False, "nullable": True, "description": "Average Celsius temperature"},
            {"name": "recorded_at", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Observation timestamp"},
        ],
    },
    {
        "name": "audit_logs",
        "description": "Internal system change audit trail",
        "columns": [
            {"name": "log_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Audit log ID"},
            {"name": "actor_username", "type": "TEXT", "primary_key": False, "nullable": False, "description": "System operator"},
            {"name": "action_type", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Operation performed"},
            {"name": "logged_at", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Event timestamp"},
        ],
    },
    {
        "name": "shipping_zones",
        "description": "Carrier regional freight rate zones",
        "columns": [
            {"name": "zone_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Zone primary key"},
            {"name": "carrier_name", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Freight carrier"},
            {"name": "base_fee", "type": "REAL", "primary_key": False, "nullable": False, "description": "Base shipping surcharge"},
            {"name": "transit_days", "type": "INTEGER", "primary_key": False, "nullable": True, "description": "Estimated transit days"},
        ],
    },
    {
        "name": "temp_imports",
        "description": "Staging table for legacy CSV ingestion",
        "columns": [
            {"name": "batch_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Import batch ID"},
            {"name": "raw_payload", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Unparsed record text"},
            {"name": "imported_at", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Ingestion date"},
        ],
    },
    {
        "name": "system_notifications",
        "description": "Queued user alert notifications",
        "columns": [
            {"name": "notif_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Notification ID"},
            {"name": "channel", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Delivery channel"},
            {"name": "sent_flag", "type": "INTEGER", "primary_key": False, "nullable": False, "description": "Whether delivered"},
        ],
    },
    {
        "name": "warehouse_bins",
        "description": "Physical warehouse shelf and bin locations",
        "columns": [
            {"name": "bin_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Bin ID"},
            {"name": "aisle_code", "type": "TEXT", "primary_key": False, "nullable": False, "description": "Aisle identifier"},
            {"name": "capacity_units", "type": "INTEGER", "primary_key": False, "nullable": False, "description": "Maximum capacity"},
        ],
    },
    {
        "name": "feature_flags",
        "description": "Application A/B experiment rollout switches",
        "columns": [
            {"name": "flag_key", "type": "TEXT", "primary_key": True, "nullable": False, "description": "Flag identifier"},
            {"name": "enabled", "type": "INTEGER", "primary_key": False, "nullable": False, "description": "Active status"},
            {"name": "rollout_pct", "type": "REAL", "primary_key": False, "nullable": False, "description": "Percentage rollout"},
        ],
    },
    {
        "name": "tax_jurisdictions",
        "description": "Municipal and state tax rate lookup",
        "columns": [
            {"name": "jurisdiction_id", "type": "INTEGER", "primary_key": True, "nullable": False, "description": "Tax zone ID"},
            {"name": "tax_rate", "type": "REAL", "primary_key": False, "nullable": False, "description": "Applicable rate"},
            {"name": "effective_year", "type": "INTEGER", "primary_key": False, "nullable": False, "description": "Fiscal year"},
        ],
    },
]

_FAKE_COLUMNS: List[Dict[str, Any]] = [
    {"name": "legacy_ref_code", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Deprecated external reference"},
    {"name": "sync_checksum", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Replication hash"},
    {"name": "internal_notes", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Back-office remarks"},
    {"name": "is_archived", "type": "INTEGER", "primary_key": False, "nullable": False, "description": "Soft-delete flag"},
    {"name": "shard_key", "type": "INTEGER", "primary_key": False, "nullable": True, "description": "Partition routing key"},
    {"name": "etl_batch_tag", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Pipeline batch marker"},
    {"name": "weight_grams", "type": "REAL", "primary_key": False, "nullable": True, "description": "Physical weight metric"},
    {"name": "approval_token", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Compliance sign-off hash"},
    {"name": "timezone_offset", "type": "INTEGER", "primary_key": False, "nullable": True, "description": "UTC offset minutes"},
    {"name": "source_system", "type": "TEXT", "primary_key": False, "nullable": True, "description": "Originating microservice"},
]

_NEAR_MATCH_MAP: Dict[str, List[str]] = {
    "order_date": ["created_date", "updated_at", "order_timestamp", "processed_date"],
    "created_at": ["registered_date", "modified_at", "created_timestamp"],
    "total_amount": ["gross_amount", "subtotal_amt", "net_total", "invoice_amount"],
    "price": ["unit_cost", "base_price", "list_price", "msrp_price"],
    "unit_price": ["sale_price", "cost_per_unit", "base_unit_price"],
    "quantity": ["order_qty", "item_count", "units_shipped"],
    "name": ["display_name", "short_title", "full_label"],
    "title": ["display_title", "headline", "short_name"],
    "rating": ["score_value", "review_score", "avg_stars"],
    "gpa": ["cumulative_gpa", "weighted_gpa", "term_score"],
    "salary": ["base_pay", "annual_comp", "gross_salary"],
    "budget": ["allocated_budget", "dept_funding", "annual_spend"],
    "plays": ["stream_count", "listen_total", "play_score"],
    "duration_seconds": ["track_length_ms", "runtime_sec", "clip_duration"],
    "release_date": ["published_date", "recorded_date", "launch_date"],
    "hire_date": ["start_date", "onboarded_at", "contract_date"],
    "review_date": ["posted_at", "edited_date", "moderated_at"],
    "status": ["order_state", "fulfillment_stage", "workflow_status"],
    "category": ["segment", "product_group", "sub_category"],
    "genre": ["subgenre", "music_style", "tag_category"],
}

_MISLEADING_DESC_TEMPLATES: List[str] = [
    "Stores the total count of items rather than monetary value",
    "Deprecated field; contains internal system hash codes",
    "Actually records the user's billing postal code",
    "Represents duration in hours (not seconds or dollars)",
    "Boolean flag (0 or 1) indicating whether record is active",
    "Contains customer email address instead of identifier",
    "Stores the secondary backup timestamp in UTC+9",
    "Represents average discount percentage across all years",
]

_WRONG_SAMPLE_POOLS: List[List[Any]] = [
    ["USD", "EUR", "GBP"],
    ["pending_review", "archived", "draft"],
    ["2018-04-12", "2019-11-03", "2020-01-19"],
    [9999, 10042, 10877],
    ["N/A", "UNKNOWN", "TEMP"],
    [0.01, 0.99, 42.5],
]

_DEFAULT_CONFIG: Dict[str, Any] = {
    "noise_types": {
        "irrelevant_injection": {
            "severity_levels": {
                "low": {"num_tables": 1, "num_columns": 2},
                "medium": {"num_tables": 2, "num_columns": 4},
                "high": {"num_tables": 4, "num_columns": 8},
            }
        },
        "near_match_distractors": {
            "severity_levels": {
                "low": {"num_distractors": 1},
                "medium": {"num_distractors": 3},
                "high": {"num_distractors": 5},
            }
        },
        "required_element_omission": {
            "severity_levels": {
                "low": {"omit_fks": 1, "omit_columns": 0, "omit_tables": 0},
                "medium": {"omit_fks": 1, "omit_columns": 1, "omit_tables": 0},
                "high": {"omit_fks": 2, "omit_columns": 2, "omit_tables": 1},
            }
        },
        "misleading_descriptions": {
            "severity_levels": {
                "low": {"num_fields": 1},
                "medium": {"num_fields": 3},
                "high": {"num_fields": 6},
            }
        },
        "stale_metadata": {
            "severity_levels": {
                "low": {"num_fields": 1},
                "medium": {"num_fields": 3},
                "high": {"num_fields": 5},
            }
        },
        "value_distractors": {
            "severity_levels": {
                "low": {"num_fields": 1},
                "medium": {"num_fields": 3},
                "high": {"num_fields": 5},
            }
        },
        "duplication_ordering": {
            "severity_levels": {
                "low": {"num_duplicates": 1, "shuffle_to_top": False},
                "medium": {"num_duplicates": 2, "shuffle_to_top": True},
                "high": {"num_duplicates": 4, "shuffle_to_top": True},
            }
        },
    }
}


def _get_tables_and_fks(schema: dict) -> Tuple[List[dict], List[dict], str, str]:
    """Handle both canonical ('tables'/'foreign_keys') and retrieved ('retrieved_tables'/'retrieved_foreign_keys') dicts."""
    t_key = "retrieved_tables" if "retrieved_tables" in schema else "tables"
    fk_key = "retrieved_foreign_keys" if "retrieved_foreign_keys" in schema else "foreign_keys"
    return schema.get(t_key, []), schema.get(fk_key, []), t_key, fk_key


class NoiseGenerator:
    """Apply controlled, reproducible schema retrieval perturbations."""

    def __init__(self, config_path: Optional[str] = None):
        if config_path and os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f) or {}
            self.config = loaded.get("noise_types", _DEFAULT_CONFIG["noise_types"])
        else:
            self.config = _DEFAULT_CONFIG["noise_types"]

    def _get_severity_cfg(self, noise_type: str, severity: str) -> dict:
        nt_cfg = self.config.get(noise_type, {})
        levels = nt_cfg.get("severity_levels", {})
        return levels.get(severity, levels.get("medium", {}))

    def apply_noise(
        self,
        schema: dict,
        noise_type: str,
        severity: str = "medium",
        gold_tables: Optional[List[str]] = None,
        gold_columns: Optional[List[str]] = None,
        seed: Optional[int] = 42,
    ) -> dict:
        """Apply a single noise perturbation to a schema context."""
        return self.apply_multiple_noise(
            schema=schema,
            noise_types=[noise_type],
            severity=severity,
            gold_tables=gold_tables,
            gold_columns=gold_columns,
            seed=seed,
        )

    def apply_multiple_noise(
        self,
        schema: dict,
        noise_types: List[str],
        severity: str = "medium",
        gold_tables: Optional[List[str]] = None,
        gold_columns: Optional[List[str]] = None,
        seed: Optional[int] = 42,
    ) -> dict:
        """Apply one or more noise types sequentially and track all perturbations."""
        working = copy.deepcopy(schema)
        all_labels: List[dict] = []
        all_added: List[dict] = []
        all_removed: List[dict] = []
        is_answerable = True

        # Ensure standard keys exist on working copy
        tables, fks, t_key, fk_key = _get_tables_and_fks(working)
        working[t_key] = tables
        working[fk_key] = fks

        gold_tables = gold_tables or []
        gold_columns = gold_columns or []

        for idx, ntype in enumerate(noise_types):
            sub_seed = (seed + idx * 101) if seed is not None else None
            sev_cfg = self._get_severity_cfg(ntype, severity)

            if ntype == "irrelevant_injection":
                working, labels, added = self._inject_irrelevant(working, sev_cfg, sub_seed)
                all_added.extend(added)
            elif ntype == "near_match_distractors":
                working, labels, added = self._add_near_matches(
                    working, sev_cfg, gold_columns, sub_seed
                )
                all_added.extend(added)
            elif ntype == "required_element_omission":
                working, labels, removed, omitted_essential = self._omit_required(
                    working, sev_cfg, gold_tables, gold_columns, sub_seed
                )
                all_removed.extend(removed)
                if omitted_essential:
                    is_answerable = False
            elif ntype == "misleading_descriptions":
                working, labels = self._add_misleading_descriptions(working, sev_cfg, sub_seed)
            elif ntype == "stale_metadata":
                working, labels = self._inject_stale_metadata(working, sev_cfg, sub_seed)
            elif ntype == "value_distractors":
                working, labels = self._add_value_distractors(working, sev_cfg, sub_seed)
            elif ntype == "duplication_ordering":
                working, labels = self._apply_duplication_ordering(
                    working, sev_cfg, all_added, sub_seed
                )
            else:
                labels = [{"type": ntype, "severity": severity, "details": f"Unknown noise type '{ntype}' skipped."}]

            for lb in labels:
                lb.setdefault("severity", severity)
            all_labels.extend(labels)

        # Keep both retrieved_* and canonical keys synchronized if needed
        tables, fks, t_key, fk_key = _get_tables_and_fks(working)
        if t_key == "retrieved_tables":
            working["tables"] = working["retrieved_tables"]
            working["foreign_keys"] = working.get("retrieved_foreign_keys", [])

        return {
            "noisy_schema": working,
            "noise_labels": all_labels,
            "is_answerable": is_answerable,
            "removed_elements": all_removed,
            "added_elements": all_added,
        }

    # ── Individual Perturbation Implementations ──────────────

    def _inject_irrelevant(
        self, schema: dict, severity_config: dict, seed: Optional[int]
    ) -> Tuple[dict, List[dict], List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        existing_names = {t["name"].lower() for t in tables}

        num_tables = int(severity_config.get("num_tables", 2))
        num_columns = int(severity_config.get("num_columns", 4))

        available_fake_tables = [
            copy.deepcopy(ft) for ft in _FAKE_TABLES if ft["name"].lower() not in existing_names
        ]
        rng.shuffle(available_fake_tables)
        chosen_tables = available_fake_tables[:num_tables]

        added: List[dict] = []
        added_table_names: List[str] = []
        for ft in chosen_tables:
            tables.append(ft)
            added_table_names.append(ft["name"])
            added.append({"name": ft["name"], "kind": "table"})

        # Inject extra irrelevant columns into existing real tables
        added_col_names: List[str] = []
        real_tables = [t for t in tables if t["name"] not in added_table_names]
        if real_tables and num_columns > 0:
            fake_cols = copy.deepcopy(_FAKE_COLUMNS)
            rng.shuffle(fake_cols)
            for col in fake_cols[:num_columns]:
                target_tbl = rng.choice(real_tables)
                existing_cols = {c["name"].lower() for c in target_tbl["columns"]}
                if col["name"].lower() not in existing_cols:
                    target_tbl["columns"].append(col)
                    added_col_names.append(f"{target_tbl['name']}.{col['name']}")
                    added.append({"name": col["name"], "kind": "column", "table": target_tbl["name"]})

        labels = [
            {
                "type": "irrelevant_injection",
                "details": (
                    f"Injected {len(added_table_names)} unrelated table(s) "
                    f"[{', '.join(added_table_names)}] and {len(added_col_names)} column(s) "
                    f"[{', '.join(added_col_names)}]."
                ),
            }
        ]
        schema[t_key] = tables
        return schema, labels, added

    def _add_near_matches(
        self,
        schema: dict,
        severity_config: dict,
        gold_columns: List[str],
        seed: Optional[int],
    ) -> Tuple[dict, List[dict], List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        num_distractors = int(severity_config.get("num_distractors", 3))

        gold_col_bare = {c.split(".")[-1].lower() for c in (gold_columns or [])}
        added: List[dict] = []
        added_names: List[str] = []

        candidates: List[Tuple[dict, dict]] = []
        for tbl in tables:
            for col in tbl.get("columns", []):
                cname = col["name"]
                if not gold_col_bare or cname.lower() in gold_col_bare:
                    candidates.append((tbl, col))

        if not candidates:
            for tbl in tables:
                for col in tbl.get("columns", []):
                    if not col.get("primary_key"):
                        candidates.append((tbl, col))

        rng.shuffle(candidates)
        for tbl, col in candidates:
            if len(added_names) >= num_distractors:
                break
            cname = col["name"]
            existing = {c["name"].lower() for c in tbl["columns"]}
            options = _NEAR_MATCH_MAP.get(
                cname.lower(),
                [f"{cname}_v2", f"alt_{cname}", f"legacy_{cname}", f"temp_{cname}"],
            )
            for opt in options:
                if opt.lower() not in existing:
                    distractor_col = {
                        "name": opt,
                        "type": col.get("type", "TEXT"),
                        "primary_key": False,
                        "nullable": True,
                        "description": f"Near-match field similar to {cname}",
                        "sample_values": col.get("sample_values", [])[:2],
                    }
                    tbl["columns"].append(distractor_col)
                    added.append({"name": opt, "kind": "near_match_column", "table": tbl["name"]})
                    added_names.append(f"{tbl['name']}.{opt} (near {cname})")
                    break

        labels = [
            {
                "type": "near_match_distractors",
                "details": (
                    f"Added {len(added_names)} near-match distractor column(s): "
                    f"{', '.join(added_names) if added_names else 'none'}."
                ),
            }
        ]
        schema[t_key] = tables
        return schema, labels, added

    def _omit_required(
        self,
        schema: dict,
        severity_config: dict,
        gold_tables: List[str],
        gold_columns: List[str],
        seed: Optional[int],
    ) -> Tuple[dict, List[dict], List[dict], bool]:
        rng = random.Random(seed)
        tables, fks, t_key, fk_key = _get_tables_and_fks(schema)

        omit_fks = int(severity_config.get("omit_fks", 1))
        omit_cols = int(severity_config.get("omit_columns", 1))
        omit_tbls = int(severity_config.get("omit_tables", 0))

        removed: List[dict] = []
        removed_desc: List[str] = []
        omitted_essential = False

        # 1. Remove foreign key relationships
        if fks and omit_fks > 0:
            gold_set = {t.lower() for t in gold_tables}
            # Prioritize FKs involving gold tables
            gold_fk_indices = [
                i for i, fk in enumerate(fks)
                if not gold_set or (fk["from_table"].lower() in gold_set or fk["to_table"].lower() in gold_set)
            ]
            indices_to_remove = set(gold_fk_indices[:omit_fks])
            new_fks = []
            for i, fk in enumerate(fks):
                if i in indices_to_remove:
                    fk_str = f"{fk['from_table']}.{fk['from_column']}->{fk['to_table']}.{fk['to_column']}"
                    removed.append({"name": fk_str, "kind": "foreign_key"})
                    removed_desc.append(f"FK {fk_str}")
                    omitted_essential = True
                else:
                    new_fks.append(fk)
            fks = new_fks

        # 2. Remove required non-PK columns
        if omit_cols > 0:
            gold_col_bare = {c.split(".")[-1].lower() for c in (gold_columns or [])}
            gold_tbl_set = {t.lower() for t in (gold_tables or [])}
            col_targets: List[Tuple[dict, dict]] = []
            for tbl in tables:
                if gold_tbl_set and tbl["name"].lower() not in gold_tbl_set:
                    continue
                for col in tbl.get("columns", []):
                    if gold_col_bare:
                        if col["name"].lower() in gold_col_bare:
                            col_targets.append((tbl, col))
                    elif not col.get("primary_key"):
                        col_targets.append((tbl, col))

            rng.shuffle(col_targets)
            for tbl, col in col_targets[:omit_cols]:
                if len(tbl["columns"]) > 1 and col in tbl["columns"]:
                    tbl["columns"].remove(col)
                    cname = f"{tbl['name']}.{col['name']}"
                    removed.append({"name": col["name"], "kind": "column", "table": tbl["name"]})
                    removed_desc.append(f"column {cname}")
                    omitted_essential = True

        # 3. Remove an entire required table (high severity)
        if omit_tbls > 0 and len(tables) > 1:
            gold_tbl_set = {t.lower() for t in (gold_tables or [])}
            tbl_candidates = [
                t for t in tables if not gold_tbl_set or t["name"].lower() in gold_tbl_set
            ]
            if not tbl_candidates:
                tbl_candidates = tables
            rng.shuffle(tbl_candidates)
            for tbl in tbl_candidates[:omit_tbls]:
                if len(tables) <= 1:
                    break
                tables.remove(tbl)
                fks = [
                    fk for fk in fks
                    if fk["from_table"] != tbl["name"] and fk["to_table"] != tbl["name"]
                ]
                removed.append({"name": tbl["name"], "kind": "table"})
                removed_desc.append(f"table {tbl['name']}")
                omitted_essential = True

        schema[t_key] = tables
        schema[fk_key] = fks
        labels = [
            {
                "type": "required_element_omission",
                "details": (
                    f"Omitted {len(removed_desc)} schema element(s): "
                    f"{', '.join(removed_desc) if removed_desc else 'none'}."
                ),
            }
        ]
        return schema, labels, removed, omitted_essential

    def _add_misleading_descriptions(
        self, schema: dict, severity_config: dict, seed: Optional[int]
    ) -> Tuple[dict, List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        num_fields = int(severity_config.get("num_fields", 3))

        all_cols = [(tbl, col) for tbl in tables for col in tbl.get("columns", [])]
        rng.shuffle(all_cols)
        modified: List[str] = []
        for tbl, col in all_cols[:num_fields]:
            col["description"] = rng.choice(_MISLEADING_DESC_TEMPLATES)
            modified.append(f"{tbl['name']}.{col['name']}")

        schema[t_key] = tables
        labels = [
            {
                "type": "misleading_descriptions",
                "details": f"Corrupted descriptions on {len(modified)} column(s): {', '.join(modified)}.",
            }
        ]
        return schema, labels

    def _inject_stale_metadata(
        self, schema: dict, severity_config: dict, seed: Optional[int]
    ) -> Tuple[dict, List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        num_fields = int(severity_config.get("num_fields", 3))

        all_cols = [(tbl, col) for tbl in tables for col in tbl.get("columns", [])]
        rng.shuffle(all_cols)
        modified: List[str] = []
        for tbl, col in all_cols[:num_fields]:
            old_name = f"old_{col['name']}_v1"
            col["description"] = (
                f"[DEPRECATED in v2.1; previously '{old_name}'; "
                f"NOTE: table may have migrated to legacy_{tbl['name']}]"
            )
            modified.append(f"{tbl['name']}.{col['name']}")

        schema[t_key] = tables
        labels = [
            {
                "type": "stale_metadata",
                "details": f"Added conflicting/stale deprecation notes to {len(modified)} field(s): {', '.join(modified)}.",
            }
        ]
        return schema, labels

    def _add_value_distractors(
        self, schema: dict, severity_config: dict, seed: Optional[int]
    ) -> Tuple[dict, List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        num_fields = int(severity_config.get("num_fields", 3))

        all_cols = [(tbl, col) for tbl in tables for col in tbl.get("columns", [])]
        rng.shuffle(all_cols)
        modified: List[str] = []
        for tbl, col in all_cols[:num_fields]:
            col["sample_values"] = rng.choice(_WRONG_SAMPLE_POOLS)
            modified.append(f"{tbl['name']}.{col['name']}")

        schema[t_key] = tables
        labels = [
            {
                "type": "value_distractors",
                "details": f"Replaced sample values with wrong-column values on {len(modified)} field(s): {', '.join(modified)}.",
            }
        ]
        return schema, labels

    def _apply_duplication_ordering(
        self,
        schema: dict,
        severity_config: dict,
        added_elements: List[dict],
        seed: Optional[int],
    ) -> Tuple[dict, List[dict]]:
        rng = random.Random(seed)
        tables, _, t_key, _ = _get_tables_and_fks(schema)
        num_dups = int(severity_config.get("num_duplicates", 2))
        shuffle_to_top = bool(severity_config.get("shuffle_to_top", True))

        added_table_names = {a["name"] for a in added_elements if a.get("kind") == "table"}

        # Duplicate columns inside tables
        dup_names: List[str] = []
        for tbl in tables:
            cols = tbl.get("columns", [])
            if cols and len(dup_names) < num_dups:
                col_copy = copy.deepcopy(rng.choice(cols))
                cols.append(col_copy)
                dup_names.append(f"{tbl['name']}.{col_copy['name']}")

        # Reorder so injected noise tables appear first (position bias)
        if shuffle_to_top and len(tables) > 1:
            noise_first = [t for t in tables if t["name"] in added_table_names]
            rest = [t for t in tables if t["name"] not in added_table_names]
            rng.shuffle(rest)
            tables = noise_first + rest

        schema[t_key] = tables
        labels = [
            {
                "type": "duplication_ordering",
                "details": (
                    f"Duplicated {len(dup_names)} column entry/entries "
                    f"and {'moved distractors to top' if shuffle_to_top else 'kept table order'}."
                ),
            }
        ]
        return schema, labels

    # ── Summaries & Benchmark Generation ──────────────────────

    def get_noise_summary(self, noise_result: dict) -> str:
        """Return a readable summary string of applied perturbations."""
        labels = noise_result.get("noise_labels", [])
        if not labels:
            return "No noise applied (clean context)."
        lines = [
            f"- [{lb.get('severity', '?').upper()}] {lb.get('type', 'unknown')}: {lb.get('details', '')}"
            for lb in labels
        ]
        ans = "Answerable" if noise_result.get("is_answerable", True) else "Unanswerable (missing required evidence)"
        lines.append(f"Status: {ans}")
        return "\n".join(lines)

    def generate_benchmark_variants(
        self,
        schema: dict,
        gold_tables: List[str],
        gold_columns: List[str],
        seed: int = 42,
    ) -> List[dict]:
        """Generate all single-type benchmark variants (7 types x 3 severities = 21 variants)."""
        variants: List[dict] = []
        for ntype in self.config.keys():
            for sev in ("low", "medium", "high"):
                res = self.apply_noise(
                    schema=schema,
                    noise_type=ntype,
                    severity=sev,
                    gold_tables=gold_tables,
                    gold_columns=gold_columns,
                    seed=seed,
                )
                res["noise_type"] = ntype
                res["severity"] = sev
                variants.append(res)
        return variants
