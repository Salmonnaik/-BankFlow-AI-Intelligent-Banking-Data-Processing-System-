/* ---------- Auth ---------- */
export type Role = "administrator" | "operator" | "viewer";

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

/* ---------- Shared enums (snake_case to match FastAPI JSON) ---------- */
export type FileFormat = "csv" | "json" | "excel";

export type FileStatus =
  | "queued" | "processing" | "validating" | "loading"
  | "completed" | "completed_with_warnings" | "failed" | "quarantined";

export type ProcessingStage =
  | "received" | "queued" | "parsing" | "schema_validation"
  | "record_validation" | "anomaly_detection" | "loading" | "finalizing"
  | "correction_submitted" | "deterministic_validation" | "saving_correction" | "anomaly_analysis"
  | "validation_failed" | "analysis_failed" | "processing_failed" | "completed";

export type BatchStatus = "registered" | "processing" | "completed" | "completed_with_errors" | "failed";
export type Severity = "low" | "medium" | "high" | "critical";
export type ResolutionStatus = "open" | "suggested" | "approved" | "rejected" | "resolved";
export type AnomalyReviewStatus = "pending" | "reviewed" | "dismissed" | "escalated";

/* ---------- Batches & files ---------- */
export interface Batch {
  id: string;
  status: BatchStatus;
  submitted_by: string;
  submitted_at: string;
  file_count: number;
  files: BankFile[];
}

/** Named BankFile so it does not shadow the browser's built-in File type used by uploads. */
export interface BankFile {
  id: string;
  batch_id: string;
  original_filename: string;
  file_type: FileFormat;
  file_size: number;
  file_hash: string;
  source: string;
  status: FileStatus;
  progress_percentage: number;
  current_stage: ProcessingStage | null;
  uploaded_at: string;
  started_at: string | null;
  completed_at: string | null;
  predicted_duration_seconds: number | null;
  actual_duration_seconds: number | null;
  total_records: number | null;
  valid_record_count: number;
  rejected_record_count: number;
  anomaly_count: number;
  error_summary: string | null;
  retry_count: number;
  can_retry: boolean;
}

export interface ProcessingJob {
  id: string;
  file_id: string;
  task_id: string;
  attempt_number: number;
  status: FileStatus;
  progress_percentage: number;
  current_stage: ProcessingStage | null;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
}

export interface ProcessingLog {
  id: string;
  file_id: string;
  stage: ProcessingStage | null;
  level: string;
  message: string;
  created_at: string;
}

/** Amounts are decimal strings. Never convert money to JS floats for storage or arithmetic. */
export interface Transaction {
  id: string;
  source_file_id: string;
  row_number: number;
  transaction_id: string;
  account_reference: string; // masked by the backend, e.g. XXXXXX4821
  amount: string;
  currency: string;
  transaction_timestamp: string;
  transaction_type: string;
  validation_status: "valid" | "rejected";
}

/* ---------- Validation & corrections ---------- */
export interface ValidationError {
  id: string;
  file_id: string;
  record_id: string | null;
  filename?: string;
  scope: "file" | "record";
  row_number: number | null;
  field_name: string | null;
  original_value: string | null;
  error_code: string;
  error_message: string;
  severity: Severity;
  suggested_value: string | null;
  confidence_score: number | null; // 0–1
  resolution_status: ResolutionStatus;
  expected_columns: string[];
}

export interface CorrectionReasonEntry {
  id: string;
  user_email: string | null;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface CorrectionSuggestion {
  id: string;
  validation_error_id: string;
  file_id: string;
  field_name: string;
  original_value: string | null;
  suggested_value: string;
  confidence_score: number; // 0–1
  method: "reference_lookup" | "fuzzy_match" | "format_normalization" | "manual";
  explanation: string;
  status: "pending" | "approved" | "rejected";
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface CorrectionJob extends ProcessingJob {
  correction_id: string;
  validation_error_id: string;
  validation_result: "pending" | "passed" | "failed";
  anomaly_analysis_result: "pending" | "completed" | "failed";
  ai_analysis_status: "advisory_only";
  valid_record_count: number;
  rejected_record_count: number;
  anomaly_count: number;
}

export interface CorrectionValidation {
  valid: boolean;
  message: string;
}

/* ---------- AI / ML ---------- */
export interface Anomaly {
  id: string;
  file_id: string;
  filename?: string;
  transaction_reference: string | null;
  row_number: number | null;
  anomaly_type: string;
  severity: Severity;
  anomaly_score: number;
  explanation: string;
  recommended_action: string;
  review_status: AnomalyReviewStatus;
  detected_at: string;
}

export interface ProcessingPrediction {
  file_id: string;
  predicted_duration_seconds: number;
  lower_bound_seconds: number | null;
  upper_bound_seconds: number | null;
  model_version: string;
  predicted_at: string;
  is_fallback: boolean; // true = heuristic estimate, not the trained model
}

export interface ModelMetric {
  name: string;
  value: number;
}

export interface ModelStatus {
  model_name: "processing_time" | "anomaly_detection" | "failure_prediction";
  status: "trained" | "training" | "insufficient_data" | "unavailable";
  version: string | null;
  trained_at: string | null;
  training_samples: number;
  metrics: ModelMetric[];
  message: string | null;
}

export interface GeminiAnalysis {
  status: "ok" | "unavailable" | "error";
  model: string | null;
  analysis: {
    explanation: string;
    likely_cause: string;
    why_validation_failed: string;
    suggested_correction: string | null;
    recommended_resolution_steps: string[];
    potential_impact: string;
    confidence: number;
    human_review_required: boolean;
  } | null;
  message: string | null;
}

/* ---------- Dashboard ---------- */
export interface DashboardSummary {
  files_processed: number;
  files_processing: number;
  files_queued: number;
  files_failed: number;
  success_rate: number | null; // 0–100, null when nothing has finished
  rejected_records: number;
  open_errors: number;
  resolved_errors: number;
  rejected_errors: number;
  files_with_anomalies: number;
  avg_processing_seconds: number | null;
  avg_predicted_seconds: number | null;
  generated_at: string;
}

export interface ThroughputPoint {
  date: string;
  files_completed: number;
  files_failed: number;
  records_processed: number;
}

export interface DurationPoint {
  file_id: string;
  filename: string;
  completed_at: string;
  predicted_seconds: number | null;
  actual_seconds: number;
}

export interface ErrorBreakdown {
  by_code: Array<{ error_code: string; count: number }>;
  by_severity: Array<{ severity: Severity; count: number }>;
}

export interface AuditLog {
  id: string;
  user_id: string | null;
  user_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SystemSettings {
  max_retries: number;
  anomaly_contamination: number;
  max_file_size_mb: number;
  max_files_per_batch: number;
  worker_concurrency: number;
}

/* ---------- API envelopes ---------- */
export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiErrorBody {
  error?: { code: string; message: string; details?: unknown };
  detail?: string | Array<{ msg: string; loc?: Array<string | number> }>;
}

/* ---------- Real-time events ---------- */
export interface FileProgressPayload {
  file_id: string;
  batch_id: string;
  status: FileStatus;
  progress_percentage: number;
  current_stage: ProcessingStage | null;
}

export interface RealtimeEventMap {
  "batch.registered": { batch_id: string; file_ids: string[] };
  "file.queued": { file_id: string; batch_id: string };
  "file.processing_started": FileProgressPayload;
  "file.progress": FileProgressPayload;
  "file.validation_completed": { file_id: string; valid_record_count: number; rejected_record_count: number };
  "file.anomaly_detected": { file_id: string; anomaly_id: string; anomaly_type: string; severity: Severity };
  "file.completed": { file_id: string; batch_id: string; status: FileStatus };
  "file.failed": { file_id: string; batch_id: string; error_message: string };
  "file.retry_started": { file_id: string; attempt_number: number };
  "correction.approved": { correction_id: string; file_id: string };
}

export type RealtimeEventType = keyof RealtimeEventMap;

export interface RealtimeMessage<T extends RealtimeEventType = RealtimeEventType> {
  type: T;
  payload: RealtimeEventMap[T];
  timestamp: string;
}
