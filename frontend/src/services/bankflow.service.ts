import { api } from "@/services/api";
import type {
  Anomaly, AuditLog, BankFile, Batch, CorrectionJob, CorrectionSuggestion, CorrectionValidation, DashboardSummary, DurationPoint,
  CorrectionReasonEntry, ErrorBreakdown, GeminiAnalysis, ModelStatus, Paginated, ProcessingJob, ProcessingLog, ProcessingPrediction,
  SystemSettings, ThroughputPoint, Transaction, ValidationError,
} from "@/types";

export interface PageParams {
  page?: number;
  page_size?: number;
}

export interface FileFilters extends PageParams {
  status?: string;
  batch_id?: string;
  search?: string;
  sort?: string;
}

export const bankflowService = {
  async uploadBatch(files: File[], onUploadProgress?: (percent: number) => void): Promise<Batch> {
    const body = new FormData();
    files.forEach((file) => body.append("files", file));
    const { data } = await api.post<Batch>("/batches", body, {
      onUploadProgress: (event) => {
        if (event.total) onUploadProgress?.(Math.round((event.loaded * 100) / event.total));
      },
    });
    return data;
  },
  async listBatches(params: PageParams = {}): Promise<Paginated<Batch>> {
    return (await api.get<Paginated<Batch>>("/batches", { params })).data;
  },
  async getBatch(id: string): Promise<Batch> {
    return (await api.get<Batch>(`/batches/${id}`)).data;
  },
  async listFiles(params: FileFilters = {}): Promise<Paginated<BankFile>> {
    return (await api.get<Paginated<BankFile>>("/files", { params })).data;
  },
  async getFile(id: string): Promise<BankFile> {
    return (await api.get<BankFile>(`/files/${id}`)).data;
  },
  async retryFile(id: string): Promise<BankFile> {
    return (await api.post<BankFile>(`/files/${id}/retry`)).data;
  },
  async fileJobs(id: string): Promise<ProcessingJob[]> {
    return (await api.get<ProcessingJob[]>(`/files/${id}/jobs`)).data;
  },
  async fileLogs(id: string): Promise<ProcessingLog[]> {
    return (await api.get<ProcessingLog[]>(`/files/${id}/logs`)).data;
  },
  async fileTransactions(id: string, params: PageParams & { validation_status?: "valid" | "rejected" } = {}): Promise<Paginated<Transaction>> {
    return (await api.get<Paginated<Transaction>>(`/files/${id}/transactions`, { params })).data;
  },
  async fileErrors(id: string, params: PageParams = {}): Promise<Paginated<ValidationError>> {
    return (await api.get<Paginated<ValidationError>>(`/files/${id}/errors`, { params })).data;
  },
  async fileAnomalies(id: string, params: PageParams = {}): Promise<Paginated<Anomaly>> {
    return (await api.get<Paginated<Anomaly>>(`/files/${id}/anomalies`, { params })).data;
  },
  async filePrediction(id: string): Promise<ProcessingPrediction> {
    return (await api.get<ProcessingPrediction>(`/files/${id}/prediction`)).data;
  },
  async validationErrors(params: PageParams & Partial<Pick<ValidationError, "file_id" | "severity" | "scope" | "resolution_status" | "error_code">> = {}): Promise<Paginated<ValidationError>> {
    return (await api.get<Paginated<ValidationError>>("/validation/errors", { params })).data;
  },
  async validationError(id: string): Promise<ValidationError> {
    return (await api.get<ValidationError>(`/validation/errors/${id}`)).data;
  },
  async geminiAnalysis(errorId: string): Promise<GeminiAnalysis> {
    return (await api.post<GeminiAnalysis>(`/validation/errors/${errorId}/gemini-analysis`)).data;
  },
  async validateCorrection(errorId: string, value: string): Promise<CorrectionValidation> {
    return (await api.post<CorrectionValidation>(`/validation/errors/${errorId}/correction/validate`, { value })).data;
  },
  async submitCorrection(
    errorId: string,
    value: string,
    reason: string,
    metadata: { file_id: string; record_id: string; field_name: string; timezone?: string },
  ): Promise<CorrectionJob> {
    return (await api.post<CorrectionJob>(`/validation/errors/${errorId}/correction/submit`, { value, reason, ...metadata })).data;
  },
  async correctionJob(jobId: string): Promise<CorrectionJob> {
    return (await api.get<CorrectionJob>(`/correction-jobs/${jobId}`)).data;
  },
  async retryCorrectionJob(jobId: string): Promise<CorrectionJob> {
    return (await api.post<CorrectionJob>(`/correction-jobs/${jobId}/retry`)).data;
  },
  async exportValidationErrors(params: Record<string, string> = {}): Promise<Blob> {
    return (await api.get<Blob>("/validation/errors/export", { params, responseType: "blob" })).data;
  },
  async corrections(params: PageParams & { status?: "pending" | "approved" | "rejected"; file_id?: string; min_confidence?: number } = {}): Promise<Paginated<CorrectionSuggestion>> {
    return (await api.get<Paginated<CorrectionSuggestion>>("/corrections", { params })).data;
  },
  async approveCorrection(id: string, value?: string): Promise<CorrectionSuggestion> {
    return (await api.post<CorrectionSuggestion>(`/corrections/${id}/approve`, value === undefined ? undefined : { value })).data;
  },
  async rejectCorrection(id: string): Promise<CorrectionSuggestion> {
    return (await api.post<CorrectionSuggestion>(`/corrections/${id}/reject`)).data;
  },
  async anomalies(params: PageParams & { file_id?: string; severity?: string; review_status?: string } = {}): Promise<Paginated<Anomaly>> {
    return (await api.get<Paginated<Anomaly>>("/anomalies", { params })).data;
  },
  async reviewAnomaly(id: string, review_status: Anomaly["review_status"]): Promise<Anomaly> {
    return (await api.patch<Anomaly>(`/anomalies/${id}`, { review_status })).data;
  },
  async dashboard(): Promise<DashboardSummary> {
    return (await api.get<DashboardSummary>("/dashboard/summary")).data;
  },
  async throughput(days = 7): Promise<ThroughputPoint[]> {
    return (await api.get<ThroughputPoint[]>("/analytics/throughput", { params: { days } })).data;
  },
  async durations(limit = 30): Promise<DurationPoint[]> {
    return (await api.get<DurationPoint[]>("/analytics/durations", { params: { limit } })).data;
  },
  async errorBreakdown(): Promise<ErrorBreakdown> {
    return (await api.get<ErrorBreakdown>("/analytics/errors")).data;
  },
  async models(): Promise<ModelStatus[]> {
    return (await api.get<ModelStatus[]>("/ai/models")).data;
  },
  async auditLogs(params: PageParams & { action?: string; entity_type?: string; entity_id?: string; user_email?: string } = {}): Promise<Paginated<AuditLog>> {
    return (await api.get<Paginated<AuditLog>>("/audit-logs", { params })).data;
  },
  async correctionHistory(correctionId: string): Promise<Paginated<CorrectionReasonEntry>> {
    return (await api.get<Paginated<CorrectionReasonEntry>>("/audit-logs", { params: { entity_type: "correction", entity_id: correctionId, page: 1, page_size: 50 } })).data;
  },
  async settings(): Promise<SystemSettings> {
    return (await api.get<SystemSettings>("/settings")).data;
  },
  async updateSettings(changes: Partial<Pick<SystemSettings, "max_retries" | "anomaly_contamination">>): Promise<SystemSettings> {
    return (await api.put<SystemSettings>("/settings", changes)).data;
  },
};