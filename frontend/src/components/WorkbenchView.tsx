"use client";

import React, { useEffect, useState } from "react";
import { Play, Copy, Check, AlertCircle, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import type { DatabaseItem, ExampleItem, GenerateResponse } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

const NOISE_OPTIONS: Array<{ id: string; label: string }> = [
  { id: "irrelevant_injection", label: "Irrelevant Injection" },
  { id: "near_match_distractors", label: "Near-Match Distractors" },
  { id: "required_element_omission", label: "Required Element Omission" },
  { id: "misleading_descriptions", label: "Misleading Descriptions" },
  { id: "stale_metadata", label: "Stale Metadata" },
  { id: "value_distractors", label: "Value Distractors" },
  { id: "duplication_ordering", label: "Duplication & Ordering" },
];

interface WorkbenchViewProps {
  databases: DatabaseItem[];
}

export function WorkbenchView({ databases }: WorkbenchViewProps) {
  const [dbId, setDbId] = useState<string>("ecommerce");
  const [examples, setExamples] = useState<ExampleItem[]>([]);
  const [selectedExIdx, setSelectedExIdx] = useState<string>("");
  const [question, setQuestion] = useState<string>(
    "Which five products had the highest total sales revenue?"
  );
  const [goldTables, setGoldTables] = useState<string[] | undefined>(undefined);
  const [goldColumns, setGoldColumns] = useState<string[] | undefined>(undefined);
  const [referenceSql, setReferenceSql] = useState<string | undefined>(undefined);

  const [contextMode, setContextMode] = useState<"Oracle" | "Clean" | "Noisy">("Noisy");
  const [noiseTypes, setNoiseTypes] = useState<string[]>([
    "irrelevant_injection",
    "near_match_distractors",
  ]);
  const [severity, setSeverity] = useState<"low" | "medium" | "high">("medium");
  const [seed, setSeed] = useState<number>(42);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<GenerateResponse | null>(null);
  const [inspectorTab, setInspectorTab] = useState<"ddl" | "noise">("ddl");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (databases.length > 0 && !databases.some((d) => d.db_id === dbId)) {
      setDbId(databases[0].db_id);
    }
  }, [databases, dbId]);

  useEffect(() => {
    if (!dbId) return;
    api
      .getExamples(dbId)
      .then((res) => {
        setExamples(res.examples);
        setSelectedExIdx("");
        if (res.examples.length > 0) {
          const first = res.examples[0];
          setQuestion(first.question);
          setGoldTables(first.gold_tables);
          setGoldColumns(first.gold_columns);
          setReferenceSql(first.reference_sql);
        }
      })
      .catch(() => setExamples([]));
  }, [dbId]);

  function handleSelectExample(idxStr: string) {
    setSelectedExIdx(idxStr);
    if (idxStr === "") return;
    const ex = examples[Number(idxStr)];
    if (!ex) return;
    setQuestion(ex.question);
    setGoldTables(ex.gold_tables);
    setGoldColumns(ex.gold_columns);
    setReferenceSql(ex.reference_sql);
  }

  function toggleNoise(id: string) {
    setNoiseTypes((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function handleRun() {
    if (!question.trim() || !dbId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.generateSQL({
        question: question.trim(),
        db_id: dbId,
        context_mode: contextMode,
        noise_types: contextMode === "Noisy" ? noiseTypes : [],
        severity,
        seed,
        gold_tables: goldTables,
        gold_columns: goldColumns,
        reference_sql: referenceSql,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pipeline execution failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleCopySql() {
    if (!result?.generation.sql) return;
    navigator.clipboard.writeText(result.generation.sql);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  const execLayer = result?.verification?.layers?.execution;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Left Configuration Column */}
      <div className="lg:col-span-4 space-y-5">
        <div className="rounded-lg border border-zinc-200 bg-white p-4 space-y-4">
          <div className="flex items-center justify-between border-b border-zinc-100 pb-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Query &amp; Database
            </h2>
            <span className="font-mono text-[11px] text-zinc-400">Stage 1-3</span>
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Target Database
            </label>
            <select
              value={dbId}
              onChange={(e) => setDbId(e.target.value)}
              className="w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
            >
              {databases.map((db) => (
                <option key={db.db_id} value={db.db_id}>
                  {db.db_id} ({db.source} · {db.table_count} tables)
                </option>
              ))}
            </select>
          </div>

          {examples.length > 0 && (
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-zinc-700">
                Load Benchmark Example ({examples.length})
              </label>
              <select
                value={selectedExIdx}
                onChange={(e) => handleSelectExample(e.target.value)}
                className="w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
              >
                <option value="">-- Select a curated or BIRD-SQL question --</option>
                {examples.map((ex, i) => (
                  <option key={i} value={String(i)}>
                    [{ex.source}] {ex.question.slice(0, 75)}
                    {ex.question.length > 75 ? "..." : ""}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Natural Language Question
            </label>
            <textarea
              rows={3}
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value);
                if (selectedExIdx !== "") {
                  setSelectedExIdx("");
                  setGoldTables(undefined);
                  setGoldColumns(undefined);
                  setReferenceSql(undefined);
                }
              }}
              placeholder="Enter a question about the selected database..."
              className="w-full rounded-md border border-zinc-300 px-3 py-2 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
            />
          </div>
        </div>

        {/* Context & Noise Controls */}
        <div className="rounded-lg border border-zinc-200 bg-white p-4 space-y-4">
          <div className="flex items-center justify-between border-b border-zinc-100 pb-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Context &amp; Noise Injection
            </h2>
            <span className="font-mono text-[11px] text-zinc-400">Perturbation</span>
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-zinc-700">
              Retrieval Context Mode
            </label>
            <div className="grid grid-cols-3 gap-1.5 rounded-md bg-zinc-100 p-1">
              {(["Oracle", "Clean", "Noisy"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setContextMode(m)}
                  className={`rounded py-1.5 text-xs font-medium transition-colors ${
                    contextMode === m
                      ? "bg-white text-zinc-900 shadow-sm"
                      : "text-zinc-600 hover:text-zinc-900"
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>

          {contextMode === "Noisy" && (
            <>
              <div className="space-y-2">
                <label className="block text-xs font-medium text-zinc-700">
                  Noise Categories ({noiseTypes.length} active)
                </label>
                <div className="space-y-1.5">
                  {NOISE_OPTIONS.map((opt) => (
                    <label
                      key={opt.id}
                      className="flex items-center gap-2 rounded border border-zinc-200 px-2.5 py-1.5 text-xs text-zinc-800 hover:bg-zinc-50 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={noiseTypes.includes(opt.id)}
                        onChange={() => toggleNoise(opt.id)}
                        className="rounded border-zinc-300 text-zinc-900 focus:ring-zinc-900"
                      />
                      <span>{opt.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <label className="block text-xs font-medium text-zinc-700">
                    Severity
                  </label>
                  <select
                    value={severity}
                    onChange={(e) =>
                      setSeverity(e.target.value as "low" | "medium" | "high")
                    }
                    className="w-full rounded-md border border-zinc-300 bg-white px-2.5 py-1.5 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="block text-xs font-medium text-zinc-700">
                    Random Seed
                  </label>
                  <input
                    type="number"
                    value={seed}
                    onChange={(e) => setSeed(Number(e.target.value) || 42)}
                    className="w-full rounded-md border border-zinc-300 px-2.5 py-1.5 font-mono text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
                  />
                </div>
              </div>
            </>
          )}

          <button
            type="button"
            onClick={handleRun}
            disabled={loading || !question.trim()}
            className="flex w-full items-center justify-center gap-2 rounded-md bg-zinc-900 px-4 py-2.5 text-xs font-medium text-white hover:bg-zinc-800 disabled:opacity-50 transition-colors"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {loading ? "Running Local SLM Pipeline..." : "Run Text-to-SQL Pipeline"}
          </button>

          {error && (
            <div className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}
        </div>
      </div>

      {/* Right Output Workspace */}
      <div className="lg:col-span-8 space-y-5">
        {!result ? (
          <div className="flex h-full min-h-[420px] flex-col items-center justify-center rounded-lg border border-dashed border-zinc-300 bg-white p-8 text-center">
            <p className="text-sm font-medium text-zinc-700">
              Ready to evaluate local SLM behavior
            </p>
            <p className="mt-1 max-w-md text-xs text-zinc-500">
              Select a database and question on the left, configure Oracle, Clean, or
              Noisy retrieval context, and run the 6-stage pipeline.
            </p>
          </div>
        ) : (
          <>
            {/* Status Strip */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-zinc-200 bg-white p-3">
                <div className="text-[11px] font-medium text-zinc-500">
                  Verification
                </div>
                <div className="mt-1">
                  <StatusBadge
                    status={
                      result.generation.abstained
                        ? "ABSTAINED"
                        : result.verification?.overall_status || "N/A"
                    }
                    size="md"
                  />
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-3">
                <div className="text-[11px] font-medium text-zinc-500">
                  Context Status
                </div>
                <div className="mt-1">
                  <StatusBadge
                    status={result.is_answerable ? "ANSWERABLE" : "UNANSWERABLE"}
                    size="md"
                  />
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-3">
                <div className="text-[11px] font-medium text-zinc-500">
                  Confidence
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-zinc-900">
                  {(result.generation.confidence * 100).toFixed(0)}%
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-3">
                <div className="text-[11px] font-medium text-zinc-500">
                  Latency
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-zinc-900">
                  {result.generation.latency_seconds.toFixed(2)}s
                </div>
              </div>
            </div>

            {/* Generated SQL Card */}
            <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
              <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-2.5">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-zinc-800">
                    Generated SQL
                  </span>
                  <span className="font-mono text-[11px] text-zinc-500">
                    {result.generation.model || result.generation.backend}
                  </span>
                </div>
                {result.generation.sql && (
                  <button
                    onClick={handleCopySql}
                    className="flex items-center gap-1 rounded border border-zinc-200 bg-white px-2 py-1 text-[11px] font-medium text-zinc-700 hover:bg-zinc-50"
                  >
                    {copied ? (
                      <Check className="h-3 w-3 text-emerald-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    {copied ? "Copied" : "Copy"}
                  </button>
                )}
              </div>
              <div className="p-4 space-y-3">
                {result.generation.abstained ? (
                  <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    Model abstained from generating SQL due to insufficient or missing
                    schema evidence.
                  </div>
                ) : (
                  <pre className="overflow-x-auto rounded-md bg-zinc-950 p-3.5 font-mono text-xs leading-relaxed text-zinc-100">
                    {result.generation.sql}
                  </pre>
                )}
                <div className="text-xs text-zinc-600">
                  <span className="font-medium text-zinc-800">Reasoning: </span>
                  {result.generation.reasoning}
                </div>

                {referenceSql && (
                  <div className="border-t border-zinc-100 pt-3 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
                        Reference SQL
                      </span>
                      {result.evaluation && (
                        <div className="flex items-center gap-2">
                          <StatusBadge
                            status={
                              result.evaluation.execution_accuracy
                                ? "PASS"
                                : result.evaluation.error_category || "FAIL"
                            }
                          />
                        </div>
                      )}
                    </div>
                    <pre className="overflow-x-auto rounded-md border border-zinc-200 bg-zinc-50 p-3 font-mono text-[11px] text-zinc-800">
                      {referenceSql.trim()}
                    </pre>
                  </div>
                )}
              </div>
            </div>

            {/* 7-Layer Verification */}
            {result.verification && (
              <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
                <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-2.5">
                  <h3 className="text-xs font-semibold text-zinc-800">
                    7-Layer Deterministic Verification
                  </h3>
                  <StatusBadge status={result.verification.overall_status} />
                </div>
                <div className="divide-y divide-zinc-100">
                  {Object.entries(result.verification.layers).map(([layer, info]) => (
                    <div
                      key={layer}
                      className="flex flex-col gap-1 px-4 py-2.5 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="flex items-center gap-3">
                        <StatusBadge status={info.status} />
                        <span className="font-mono text-xs font-medium capitalize text-zinc-800">
                          {layer.replace("_", " ")}
                        </span>
                      </div>
                      <span className="text-xs text-zinc-600 sm:text-right">
                        {info.details}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Query Execution Result */}
            {execLayer?.result && execLayer.result.columns.length > 0 && (
              <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
                <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-2.5">
                  <h3 className="text-xs font-semibold text-zinc-800">
                    Query Execution Output
                  </h3>
                  <span className="font-mono text-[11px] text-zinc-500">
                    {execLayer.row_count} row(s)
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-zinc-200 text-xs">
                    <thead className="bg-zinc-50">
                      <tr>
                        {execLayer.result.columns.map((col, idx) => (
                          <th
                            key={idx}
                            className="px-3 py-2 text-left font-mono text-[11px] font-semibold text-zinc-600"
                          >
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 bg-white">
                      {execLayer.result.sample_rows.map((row, rIdx) => (
                        <tr key={rIdx} className="hover:bg-zinc-50">
                          {row.map((cell, cIdx) => (
                            <td
                              key={cIdx}
                              className="whitespace-nowrap px-3 py-1.5 font-mono text-[11px] text-zinc-800"
                            >
                              {cell === null ? (
                                <span className="text-zinc-400">NULL</span>
                              ) : (
                                String(cell)
                              )}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Schema Context & Noise Inspector */}
            <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
              <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4">
                <div className="flex gap-4">
                  <button
                    onClick={() => setInspectorTab("ddl")}
                    className={`border-b-2 py-2.5 text-xs font-medium transition-colors ${
                      inspectorTab === "ddl"
                        ? "border-zinc-900 text-zinc-900"
                        : "border-transparent text-zinc-500 hover:text-zinc-800"
                    }`}
                  >
                    Retrieved Schema DDL
                  </button>
                  <button
                    onClick={() => setInspectorTab("noise")}
                    className={`border-b-2 py-2.5 text-xs font-medium transition-colors ${
                      inspectorTab === "noise"
                        ? "border-zinc-900 text-zinc-900"
                        : "border-transparent text-zinc-500 hover:text-zinc-800"
                    }`}
                  >
                    Noise Perturbation Log
                  </button>
                </div>
                <span className="font-mono text-[11px] text-zinc-500">
                  Mode: {result.context_mode}
                </span>
              </div>

              <div className="p-4">
                {inspectorTab === "ddl" ? (
                  <pre className="max-h-80 overflow-auto rounded-md bg-zinc-50 border border-zinc-200 p-3 font-mono text-[11px] leading-relaxed text-zinc-800">
                    {result.schema_ddl}
                  </pre>
                ) : (
                  <pre className="max-h-80 overflow-auto rounded-md bg-zinc-50 border border-zinc-200 p-3 font-mono text-[11px] leading-relaxed text-zinc-800 whitespace-pre-wrap">
                    {result.noise_summary}
                  </pre>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
