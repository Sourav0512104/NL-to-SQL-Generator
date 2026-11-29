"use client";

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { BenchmarkResults } from "@/lib/types";

export function MetricsView() {
  const [data, setData] = useState<BenchmarkResults | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getBenchmarkResults()
      .then((res) => setData(res))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Could not load benchmark results.")
      )
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="rounded-lg border border-zinc-200 bg-white p-8 text-center text-xs text-zinc-500">
        Loading Phase-1 benchmark results...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-6 text-xs text-amber-900">
        {error || "No benchmark results found. Run `python -m src.run_phase1_benchmark` first."}
      </div>
    );
  }

  const kpis = [
    { label: "Total Evaluations", value: String(data.total) },
    { label: "Execution Accuracy", value: `${(data.execution_accuracy * 100).toFixed(1)}%` },
    { label: "Valid SQL Rate", value: `${(data.valid_sql_rate * 100).toFixed(1)}%` },
    { label: "Hallucination Rate", value: `${(data.schema_hallucination_rate * 100).toFixed(1)}%` },
    { label: "Abstention F1", value: `${(data.abstention_f1 * 100).toFixed(1)}%` },
    { label: "Coverage", value: `${(data.coverage * 100).toFixed(1)}%` },
  ];

  const noiseEntries = Object.entries(data.per_noise_type);

  return (
    <div className="space-y-6">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-lg border border-zinc-200 bg-white p-4"
          >
            <div className="text-[11px] font-medium text-zinc-500">{kpi.label}</div>
            <div className="mt-1 font-mono text-xl font-semibold text-zinc-900">
              {kpi.value}
            </div>
          </div>
        ))}
      </div>

      {/* Per Noise Type Bar Comparison */}
      <div className="rounded-lg border border-zinc-200 bg-white p-5 space-y-4">
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-sm font-semibold text-zinc-900">
              Execution Accuracy vs. Hallucination Rate by Noise Condition
            </h3>
            <p className="text-xs text-zinc-500">
              Demonstrating baseline SLM degradation across 7 schema noise categories
            </p>
          </div>
          <div className="flex items-center gap-4 text-[11px] text-zinc-600">
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-zinc-900" />
              Execution Accuracy
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-rose-500" />
              Hallucination Rate
            </span>
          </div>
        </div>

        <div className="space-y-3">
          {noiseEntries.map(([name, m]) => (
            <div key={name} className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono font-medium text-zinc-800">{name}</span>
                <span className="font-mono text-[11px] text-zinc-500">
                  EX {(m.execution_accuracy * 100).toFixed(1)}% · Halluc{" "}
                  {(m.hallucination_rate * 100).toFixed(1)}% · n={m.count}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                <div className="h-2.5 w-full rounded bg-zinc-100 overflow-hidden">
                  <div
                    className="h-full bg-zinc-900 transition-all"
                    style={{ width: `${Math.min(100, m.execution_accuracy * 100)}%` }}
                  />
                </div>
                <div className="h-2.5 w-full rounded bg-zinc-100 overflow-hidden">
                  <div
                    className="h-full bg-rose-500 transition-all"
                    style={{ width: `${Math.min(100, m.hallucination_rate * 100)}%` }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Detailed Breakdown Table */}
      <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
        <div className="border-b border-zinc-200 bg-zinc-50 px-4 py-2.5 text-xs font-semibold text-zinc-800">
          Per-Noise-Type Metrics Table
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-zinc-200 text-xs">
            <thead className="bg-zinc-50 text-[11px] text-zinc-500">
              <tr>
                <th className="px-4 py-2.5 text-left font-medium">Condition</th>
                <th className="px-4 py-2.5 text-right font-medium">Count</th>
                <th className="px-4 py-2.5 text-right font-medium">Exec Acc</th>
                <th className="px-4 py-2.5 text-right font-medium">Valid SQL</th>
                <th className="px-4 py-2.5 text-right font-medium">Hallucination</th>
                <th className="px-4 py-2.5 text-right font-medium">Abstention</th>
                <th className="px-4 py-2.5 text-right font-medium">Retention</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {noiseEntries.map(([name, m]) => (
                <tr key={name} className="hover:bg-zinc-50">
                  <td className="px-4 py-2 font-mono font-medium text-zinc-900">
                    {name}
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-zinc-600">
                    {m.count}
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-zinc-900">
                    {(m.execution_accuracy * 100).toFixed(1)}%
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-zinc-600">
                    {(m.valid_sql_rate * 100).toFixed(1)}%
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-rose-600">
                    {(m.hallucination_rate * 100).toFixed(1)}%
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-zinc-600">
                    {(m.abstention_rate * 100).toFixed(1)}%
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-zinc-700">
                    {m.robustness_retention !== undefined
                      ? `${(m.robustness_retention * 100).toFixed(1)}%`
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Severity & Error Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
          <div className="border-b border-zinc-200 bg-zinc-50 px-4 py-2.5 text-xs font-semibold text-zinc-800">
            By Noise Severity
          </div>
          <div className="divide-y divide-zinc-100">
            {Object.entries(data.per_severity).map(([sev, m]) => (
              <div
                key={sev}
                className="flex items-center justify-between px-4 py-2.5 text-xs"
              >
                <span className="font-mono font-medium uppercase text-zinc-800">
                  {sev}
                </span>
                <span className="font-mono text-zinc-600">
                  EX {(m.execution_accuracy * 100).toFixed(1)}% · Halluc{" "}
                  {(m.hallucination_rate * 100).toFixed(1)}% · Cov{" "}
                  {(m.coverage * 100).toFixed(1)}%
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
          <div className="border-b border-zinc-200 bg-zinc-50 px-4 py-2.5 text-xs font-semibold text-zinc-800">
            Error Category Breakdown
          </div>
          <div className="divide-y divide-zinc-100">
            {Object.entries(data.error_breakdown).map(([cat, count]) => (
              <div
                key={cat}
                className="flex items-center justify-between px-4 py-2.5 text-xs"
              >
                <span className="font-mono text-zinc-800">{cat}</span>
                <span className="font-mono font-semibold text-zinc-900">
                  {count}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
