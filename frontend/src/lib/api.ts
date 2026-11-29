import type {
  BenchmarkResults,
  CompareResponse,
  DatabaseItem,
  ExampleItem,
  GenerateResponse,
  HealthResponse,
  NoiseTaxonomyResponse,
  SchemaResponse,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API error (${res.status}): ${text}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => apiFetch<HealthResponse>("/api/health"),

  getDatabases: () => apiFetch<{ databases: DatabaseItem[] }>("/api/databases"),

  getSchema: (dbId: string) => apiFetch<SchemaResponse>(`/api/schema/${dbId}`),

  getExamples: (dbId: string) =>
    apiFetch<{ db_id: string; examples: ExampleItem[] }>(`/api/examples/${dbId}`),

  getNoiseTaxonomy: () => apiFetch<NoiseTaxonomyResponse>("/api/noise-taxonomy"),

  getBenchmarkResults: () => apiFetch<BenchmarkResults>("/api/benchmark/results"),

  generateSQL: (payload: {
    question: string;
    db_id: string;
    context_mode: "Clean" | "Noisy" | "Oracle";
    noise_types: string[];
    severity: "low" | "medium" | "high";
    seed?: number;
    gold_tables?: string[];
    gold_columns?: string[];
    reference_sql?: string;
  }) =>
    apiFetch<GenerateResponse>("/api/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  compareModes: (payload: {
    question: string;
    db_id: string;
    noise_types: string[];
    severity: "low" | "medium" | "high";
    gold_tables?: string[];
    gold_columns?: string[];
    reference_sql?: string;
  }) =>
    apiFetch<CompareResponse>("/api/compare", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
