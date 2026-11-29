export interface GeneratorInfo {
  backend: string;
  model: string;
}

export interface HardwareInfo {
  torch_installed: boolean;
  cuda_available: boolean;
  device_name: string;
}

export interface HealthResponse {
  status: string;
  generator: GeneratorInfo;
  hardware: HardwareInfo;
  database_count: number;
  has_bird_dev: boolean;
  has_benchmark_results: boolean;
}

export interface DatabaseItem {
  db_id: string;
  source: "Sample" | "BIRD-SQL";
  table_count: number;
  fk_count: number;
}

export interface ColumnSchema {
  name: string;
  type: string;
  primary_key: boolean;
  nullable: boolean;
  description?: string;
  sample_values?: (string | number | boolean | null)[];
}

export interface TableSchema {
  name: string;
  description?: string;
  columns: ColumnSchema[];
}

export interface ForeignKeySchema {
  from_table: string;
  from_column: string;
  to_table: string;
  to_column: string;
}

export interface CanonicalSchema {
  db_id: string;
  db_path?: string;
  tables: TableSchema[];
  foreign_keys: ForeignKeySchema[];
}

export interface SchemaResponse {
  schema: CanonicalSchema;
  ddl: string;
}

export interface ExampleItem {
  question: string;
  evidence?: string;
  question_with_evidence?: string;
  gold_tables?: string[];
  gold_columns?: string[];
  reference_sql?: string;
  difficulty?: string;
  notes?: string;
  source: string;
}

export interface VerificationLayer {
  status: "PASS" | "FLAG" | "FAIL";
  details: string;
  invalid?: Array<{ type: string; name: string; reason: string; table?: string }>;
  result?: {
    columns: string[];
    sample_rows: unknown[][];
  } | null;
  row_count?: number | null;
  plan?: string[];
  warnings?: string[];
}

export interface VerificationReport {
  overall_status: string;
  layers: Record<string, VerificationLayer>;
  error_summary: string[];
}

export interface GenerationResult {
  sql: string | null;
  abstained: boolean;
  reasoning: string;
  confidence: number;
  raw_output?: string;
  latency_seconds: number;
  model?: string;
  backend?: string;
}

export interface EvaluationResult {
  abstained: boolean;
  is_answerable: boolean;
  appropriate_abstention: boolean;
  exact_match: boolean;
  execution_accuracy: boolean;
  valid_sql: boolean;
  has_hallucination: boolean;
  invalid_identifiers: unknown[];
  verification_status?: string;
  error_category: string | null;
}

export interface NoiseResult {
  noise_labels: Array<{ type: string; severity: string; details: string }>;
  is_answerable: boolean;
  removed_elements: Array<{ name: string; kind: string; table?: string }>;
  added_elements: Array<{ name: string; kind: string; table?: string }>;
}

export interface GenerateResponse {
  question: string;
  db_id: string;
  context_mode: string;
  schema_ddl: string;
  noise_summary: string;
  noise_result: NoiseResult | null;
  is_answerable: boolean;
  retrieval_metrics: {
    table_precision: number;
    table_recall: number;
    table_f1: number;
    column_recall: number;
    missing_tables: string[];
    missing_columns: string[];
  } | null;
  generation: GenerationResult;
  verification: VerificationReport | null;
  evaluation: EvaluationResult | null;
}

export interface CompareResponse {
  comparison: {
    Oracle: GenerateResponse;
    Clean: GenerateResponse;
    Noisy: GenerateResponse;
  };
}

export interface NoiseTypeConfig {
  description: string;
  tests: string;
  severity_levels: Record<string, Record<string, unknown>>;
}

export interface NoiseTaxonomyResponse {
  noise_types: Record<string, NoiseTypeConfig>;
}

export interface BenchmarkResults {
  total: number;
  exact_match: number;
  execution_accuracy: number;
  valid_sql_rate: number;
  schema_hallucination_rate: number;
  abstention_precision: number;
  abstention_recall: number;
  abstention_f1: number;
  coverage: number;
  selective_accuracy: number;
  per_noise_type: Record<
    string,
    {
      count: number;
      execution_accuracy: number;
      exact_match: number;
      valid_sql_rate: number;
      hallucination_rate: number;
      abstention_rate: number;
      robustness_retention?: number;
    }
  >;
  per_severity: Record<
    string,
    {
      count: number;
      execution_accuracy: number;
      hallucination_rate: number;
      coverage: number;
    }
  >;
  error_breakdown: Record<string, number>;
}
