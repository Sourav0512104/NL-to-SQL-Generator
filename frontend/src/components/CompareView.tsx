"use client";

import React, { useEffect, useState } from "react";
import { GitCompare, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import type { CompareResponse, DatabaseItem, ExampleItem } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

interface CompareViewProps {
  databases: DatabaseItem[];
}

export function CompareView({ databases }: CompareViewProps) {
  const [dbId, setDbId] = useState("ecommerce");
  const [examples, setExamples] = useState<ExampleItem[]>([]);
  const [question, setQuestion] = useState(
    "Which five products had the highest total sales revenue?"
  );
  const [referenceSql, setReferenceSql] = useState<string | undefined>(undefined);
  const [goldTables, setGoldTables] = useState<string[] | undefined>(undefined);
  const [goldColumns, setGoldColumns] = useState<string[] | undefined>(undefined);
  const [severity, setSeverity] = useState<"low" | "medium" | "high">("medium");
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!dbId) return;
    api
      .getExamples(dbId)
      .then((res) => {
        setExamples(res.examples);
        if (res.examples.length > 0) {
          const ex = res.examples[0];
          setQuestion(ex.question);
          setReferenceSql(ex.reference_sql);
          setGoldTables(ex.gold_tables);
          setGoldColumns(ex.gold_columns);
        }
      })
      .catch(() => setExamples([]));
  }, [dbId]);

  async function handleCompare() {
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.compareModes({
        question: question.trim(),
        db_id: dbId,
        noise_types: [
          "irrelevant_injection",
          "near_match_distractors",
          "misleading_descriptions",
        ],
        severity,
        gold_tables: goldTables,
        gold_columns: goldColumns,
        reference_sql: referenceSql,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-zinc-200 bg-white p-4">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12 items-end">
          <div className="md:col-span-3 space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Database
            </label>
            <select
              value={dbId}
              onChange={(e) => setDbId(e.target.value)}
              className="w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900"
            >
              {databases.map((db) => (
                <option key={db.db_id} value={db.db_id}>
                  {db.db_id} ({db.source})
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-5 space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Question
            </label>
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              className="w-full rounded-md border border-zinc-300 px-3 py-2 text-xs text-zinc-900"
            />
          </div>

          <div className="md:col-span-2 space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Noise Severity
            </label>
            <select
              value={severity}
              onChange={(e) =>
                setSeverity(e.target.value as "low" | "medium" | "high")
              }
              className="w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <button
              onClick={handleCompare}
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-md bg-zinc-900 px-4 py-2 text-xs font-medium text-white hover:bg-zinc-800 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <GitCompare className="h-3.5 w-3.5" />
              )}
              Compare
            </button>
          </div>
        </div>

        {examples.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {examples.slice(0, 5).map((ex, idx) => (
              <button
                key={idx}
                onClick={() => {
                  setQuestion(ex.question);
                  setReferenceSql(ex.reference_sql);
                  setGoldTables(ex.gold_tables);
                  setGoldColumns(ex.gold_columns);
                }}
                className="rounded border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-[11px] text-zinc-700 hover:bg-zinc-100 truncate max-w-xs"
              >
                {ex.question}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {data && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {(["Oracle", "Clean", "Noisy"] as const).map((mode) => {
            const item = data.comparison[mode];
            return (
              <div
                key={mode}
                className="flex flex-col rounded-lg border border-zinc-200 bg-white overflow-hidden"
              >
                <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-2.5">
                  <span className="text-xs font-semibold text-zinc-900">
                    {mode} Context
                  </span>
                  <div className="flex items-center gap-1.5">
                    {item.evaluation && (
                      <StatusBadge
                        status={
                          item.evaluation.execution_accuracy ? "EX PASS" : "EX FAIL"
                        }
                      />
                    )}
                    <StatusBadge
                      status={
                        item.generation.abstained
                          ? "ABSTAINED"
                          : item.verification?.overall_status || "N/A"
                      }
                    />
                  </div>
                </div>

                <div className="flex-1 p-4 space-y-3">
                  <div className="flex items-center justify-between text-[11px] text-zinc-500 font-mono">
                    <span>Conf: {(item.generation.confidence * 100).toFixed(0)}%</span>
                    <span>{item.generation.latency_seconds.toFixed(2)}s</span>
                  </div>

                  {item.generation.sql ? (
                    <pre className="overflow-x-auto rounded-md bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-100">
                      {item.generation.sql}
                    </pre>
                  ) : (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      Model abstained.
                    </div>
                  )}

                  <p className="text-xs text-zinc-600">
                    <span className="font-medium text-zinc-800">Reasoning: </span>
                    {item.generation.reasoning}
                  </p>

                  {item.verification?.error_summary &&
                    item.verification.error_summary.length > 0 && (
                      <div className="rounded border border-rose-200 bg-rose-50 p-2.5 text-[11px] text-rose-800 space-y-1">
                        <div className="font-semibold">Verifier Issues:</div>
                        {item.verification.error_summary.map((e, idx) => (
                          <div key={idx}>• {e}</div>
                        ))}
                      </div>
                    )}

                  {mode === "Noisy" && (
                    <div className="rounded border border-zinc-200 bg-zinc-50 p-2.5 font-mono text-[10px] text-zinc-600 whitespace-pre-wrap">
                      {item.noise_summary}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
