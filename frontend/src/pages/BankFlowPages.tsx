import { useDeferredValue, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Temporal } from "@js-temporal/polyfill";
import { ArrowLeft, BrainCircuit, Check, Download, FileUp, RotateCw, UploadCloud } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { PageHeader } from "@/components/common/PageHeader";
import { PageLoader } from "@/components/common/Loaders";
import { SeverityBadge, StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { env } from "@/config/env";
import { bankflowService } from "@/services/bankflow.service";
import { toApiError } from "@/services/api";
import type { Anomaly, CorrectionJob, Severity, SystemSettings, ValidationError } from "@/types";
import { useAuth } from "@/hooks/useAuth";

const inputClass = "h-9 rounded-md border bg-background px-3 text-sm";
const tableClass = "w-full min-w-[720px] text-left text-sm";
const cellClass = "border-b px-4 py-3 align-top";
const number = new Intl.NumberFormat();

function TableFrame({ children }: { children: ReactNode }) {
  return <div className="overflow-x-auto rounded-lg border bg-card"><table className={tableClass}>{children}</table></div>;
}

function Pager({ page, total, pageSize, onChange }: { page: number; total: number; pageSize: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return <div className="mt-4 flex items-center justify-between gap-3 text-sm text-muted-foreground">
    <span>{total ? `${(page - 1) * pageSize + 1}-${Math.min(page * pageSize, total)} of ${number.format(total)}` : "0 results"}</span>
    <div className="flex gap-2"><Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</Button><Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onChange(page + 1)}>Next</Button></div>
  </div>;
}

function QueryFailure({ error, retry }: { error: unknown; retry: () => void }) {
  return <ErrorState error={error} onRetry={retry} />;
}

function Metric({ label, value, detail }: { label: string; value: string | number; detail?: string }) {
  return <div className="rounded-lg border bg-card p-4"><p className="text-sm text-muted-foreground">{label}</p><p className="mt-2 text-2xl font-semibold tabular-nums">{value}</p>{detail && <p className="mt-1 text-xs text-muted-foreground">{detail}</p>}</div>;
}

function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function TextCell({ children }: { children: ReactNode }) {
  return <td className={cellClass}>{children}</td>;
}

export function OverviewPage() {
  const location = useLocation();
  const summary = useQuery({ queryKey: ["dashboard"], queryFn: () => bankflowService.dashboard(), refetchInterval: 15_000 });
  const recent = useQuery({ queryKey: ["files", "recent"], queryFn: () => bankflowService.listFiles({ page: 1, page_size: 5, sort: "-uploaded_at" }), refetchInterval: 15_000 });
  const successMessage = (location.state as { successMessage?: string } | null)?.successMessage ?? null;
  if (summary.isPending) return <PageLoader label="Loading operational summary…" />;
  if (summary.isError) return <QueryFailure error={summary.error} retry={() => void summary.refetch()} />;
  const data = summary.data;
  return <>
    <PageHeader title="Operational overview" description="Current processing activity and outcomes from the BankFlow API." />
    {successMessage && <p role="status" className="mb-4 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700">{successMessage}</p>}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Files processed" value={number.format(data.files_processed)} detail={data.success_rate === null ? "No completed files yet" : `${data.success_rate}% success rate`} />
      <Metric label="In progress" value={number.format(data.files_processing)} detail={`${number.format(data.files_queued)} queued`} />
      <Metric label="Failed or quarantined" value={number.format(data.files_failed)} />
      <Metric label="Rejected records" value={number.format(data.rejected_records)} detail={`${number.format(data.files_with_anomalies)} files with anomalies`} />
      <Metric label="Open errors" value={number.format(data.open_errors)} />
      <Metric label="Resolved errors" value={number.format(data.resolved_errors)} />
      <Metric label="Rejected errors" value={number.format(data.rejected_errors)} />
    </div>
    <div className="mt-8"><PageHeader title="Recent files" actions={<Button asChild size="sm" variant="outline"><Link to="/monitoring">View monitoring</Link></Button>} />
      {recent.isError ? <QueryFailure error={recent.error} retry={() => void recent.refetch()} /> : recent.isPending ? <PageLoader /> : recent.data.items.length === 0 ? <EmptyState title="No files submitted yet" description="Uploaded batches will appear here as soon as the API registers them." /> :
        <TableFrame><thead><tr>{["File", "Status", "Progress", "Records", "Uploaded"].map((heading) => <th key={heading} className={cellClass}>{heading}</th>)}</tr></thead><tbody>{recent.data.items.map((file) => <tr key={file.id}><TextCell><Link className="font-medium text-primary hover:underline" to={`/monitoring/${file.id}`}>{file.original_filename}</Link><span className="mt-1 block font-mono text-xs text-muted-foreground">{file.id}</span></TextCell><TextCell><StatusBadge status={file.status} /></TextCell><TextCell>{Math.round(file.progress_percentage)}%</TextCell><TextCell>{file.valid_record_count} valid / {file.rejected_record_count} rejected</TextCell><TextCell>{dateTime(file.uploaded_at)}</TextCell></tr>)}</tbody></TableFrame>}
    </div>
  </>;
}

export function UploadPage() {
  const queryClient = useQueryClient();
  const location = useLocation();
  const correctionContext = location.state as { correctionFileId?: string; correctionFileName?: string; correctionCode?: string } | null;
  const [files, setFiles] = useState<File[]>([]);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => bankflowService.uploadBatch(files, setProgress),
    onSuccess: async () => { await Promise.all([queryClient.invalidateQueries({ queryKey: ["files"] }), queryClient.invalidateQueries({ queryKey: ["batches"] }), queryClient.invalidateQueries({ queryKey: ["dashboard"] })]); setFiles([]); },
    onError: (reason) => setError(toApiError(reason).message),
  });
  const batchQuery = useQuery({
    queryKey: ["batch", mutation.data?.id],
    queryFn: () => bankflowService.getBatch(mutation.data!.id),
    enabled: Boolean(mutation.data?.id),
    refetchInterval: (query) => query.state.data?.files.some((file) => !["completed", "completed_with_warnings", "failed", "quarantined"].includes(file.status)) ? 1_500 : false,
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (files.length < 1 || files.length > 5) { setError("Choose between one and five files."); return; }
    const oversized = files.find((file) => file.size > env.maxFileSizeMb * 1024 * 1024);
    if (oversized) { setError(`${oversized.name} exceeds the ${env.maxFileSizeMb} MB upload limit.`); return; }
    mutation.mutate();
  }
  return <>
    <PageHeader title="Batch upload" description="Submit one to five CSV, JSON, or Excel files for validation and processing." />
    {correctionContext?.correctionFileId && <p role="status" className="mb-4 rounded-md border border-amber-500/40 bg-amber-500/5 px-3 py-2 text-sm">Upload a corrected replacement for {correctionContext.correctionFileName ?? correctionContext.correctionFileId}. {correctionContext.correctionCode ?? "File-level issue"} requires a new file; the original upload is unchanged.</p>}
    <form className="max-w-3xl space-y-5" onSubmit={submit}>
      <label className="flex min-h-44 cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed bg-card px-5 text-center hover:bg-muted/30">
        <UploadCloud className="mb-3 size-7 text-primary" aria-hidden />
        <span className="font-medium">Select files to upload</span>
        <span className="mt-1 text-sm text-muted-foreground">CSV, JSON, XLSX, XLS · up to 1 GB each</span>
        <input className="sr-only" type="file" multiple accept=".csv,.json,.xlsx,.xls" onChange={(event) => { const selected = Array.from(event.target.files ?? []); setFiles(selected); setError(selected.length > 5 ? "A batch can contain at most five files." : null); }} />
      </label>
      {files.length > 0 && <ul className="divide-y rounded-lg border bg-card">{files.map((file) => <li key={`${file.name}-${file.size}-${file.lastModified}`} className="flex flex-wrap justify-between gap-2 px-4 py-3 text-sm"><span>{file.name}</span><span className="text-muted-foreground">{(file.size / 1024 / 1024).toFixed(2)} MB</span></li>)}</ul>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {mutation.isPending && <div aria-live="polite"><div className="mb-1 flex justify-between text-sm"><span>Uploading batch</span><span>{progress}%</span></div><progress className="h-2 w-full accent-primary" max={100} value={progress} /></div>}
      <Button type="submit" disabled={mutation.isPending || files.length === 0}><UploadCloud className="size-4" aria-hidden />{mutation.isPending ? "Uploading…" : "Submit batch"}</Button>
    </form>
    {mutation.isSuccess && (() => { const batch = batchQuery.data ?? mutation.data; return <section className="mt-8"><PageHeader title="Batch status" description={`Batch ${batch.id} · ${batch.file_count} files · ${batch.status}${batchQuery.isFetching ? " · refreshing" : ""}`} />
      {batchQuery.isError && <p role="alert" className="mb-3 text-sm text-destructive">Batch refresh failed: {toApiError(batchQuery.error).message}</p>}
      {correctionContext?.correctionFileId && batchQuery.data && (() => {
        const terminal = batchQuery.data.files.every((file) => ["completed", "completed_with_warnings", "failed", "quarantined"].includes(file.status));
        const failedFile = batchQuery.data.files.find((file) => ["failed", "quarantined"].includes(file.status));
        return <p role="status" className={`mb-3 rounded-md border px-3 py-2 text-sm ${failedFile ? "border-destructive/40 bg-destructive/5 text-destructive" : "bg-muted"}`}>
          {terminal ? failedFile ? `Replacement validation failed: ${failedFile.error_summary ?? failedFile.status}. The original upload remains unchanged.` : "Replacement processing completed. Review the deterministic validation outcomes below; the original upload remains unchanged." : "The replacement is still being validated. The original upload remains unchanged."}
        </p>;
      })()}
      <TableFrame><thead><tr>{["File", "Status", "Stage", "Progress", "Outcome"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{batch.files.map((file) => <tr key={file.id}><TextCell><Link className="font-medium text-primary hover:underline" to={`/monitoring/${file.id}`}>{file.original_filename}</Link></TextCell><TextCell><StatusBadge status={file.status} /></TextCell><TextCell>{file.current_stage ?? "—"}</TextCell><TextCell>{file.progress_percentage}%</TextCell><TextCell>{file.error_summary ?? `${file.valid_record_count} valid · ${file.rejected_record_count} rejected`}</TextCell></tr>)}</tbody></TableFrame>
    </section>; })()}
  </>;
}

export function MonitoringPage() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const query = useQuery({ queryKey: ["files", page, status, deferredSearch], queryFn: () => bankflowService.listFiles({ page, page_size: 25, status: status || undefined, search: deferredSearch || undefined }), refetchInterval: 5_000 });
  return <>
    <PageHeader title="File monitoring" description="Processing status, validation counts, and retry eligibility." />
    <div className="mb-4 flex flex-wrap gap-2"><Input className="max-w-xs" placeholder="Search filename or ID" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /><select className={inputClass} value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{["queued", "processing", "validating", "loading", "completed", "completed_with_warnings", "failed", "quarantined"].map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></div>
    {query.isPending ? <PageLoader /> : query.isError ? <QueryFailure error={query.error} retry={() => void query.refetch()} /> : query.data.items.length === 0 ? <EmptyState title="No matching files" description="Try another status or search term." /> : <><TableFrame><thead><tr>{["File", "Status", "Stage", "Progress", "Records", "Uploaded"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{query.data.items.map((file) => <tr key={file.id}><TextCell><Link className="font-medium text-primary hover:underline" to={`/monitoring/${file.id}`}>{file.original_filename}</Link><span className="mt-1 block text-xs text-muted-foreground">Batch {file.batch_id}</span></TextCell><TextCell><StatusBadge status={file.status} /></TextCell><TextCell>{file.current_stage ?? "—"}</TextCell><TextCell><div className="min-w-24">{file.progress_percentage}%<progress className="mt-1 block h-1.5 w-full accent-primary" max={100} value={file.progress_percentage} /></div></TextCell><TextCell>{file.valid_record_count} valid / {file.rejected_record_count} rejected</TextCell><TextCell>{dateTime(file.uploaded_at)}</TextCell></tr>)}</tbody></TableFrame><Pager page={page} total={query.data.total} pageSize={query.data.page_size} onChange={setPage} /></>}
  </>;
}

type DetailTab = "summary" | "jobs" | "logs" | "transactions" | "errors" | "anomalies" | "prediction";

export function FileDetailsPage() {
  const { fileId = "" } = useParams();
  const [tab, setTab] = useState<DetailTab>("summary");
  const [detailPage, setDetailPage] = useState(1);
  const queryClient = useQueryClient();
  const file = useQuery({ queryKey: ["file", fileId], queryFn: () => bankflowService.getFile(fileId), refetchInterval: 5_000, enabled: Boolean(fileId) });
  const jobs = useQuery({ queryKey: ["file", fileId, "jobs"], queryFn: () => bankflowService.fileJobs(fileId), enabled: tab === "jobs" });
  const logs = useQuery({ queryKey: ["file", fileId, "logs"], queryFn: () => bankflowService.fileLogs(fileId), enabled: tab === "logs" });
  const transactions = useQuery({ queryKey: ["file", fileId, "transactions", detailPage], queryFn: () => bankflowService.fileTransactions(fileId, { page: detailPage, page_size: 50 }), enabled: tab === "transactions" });
  const errors = useQuery({ queryKey: ["file", fileId, "errors", detailPage], queryFn: () => bankflowService.fileErrors(fileId, { page: detailPage, page_size: 50 }), enabled: tab === "errors" });
  const anomalies = useQuery({ queryKey: ["file", fileId, "anomalies", detailPage], queryFn: () => bankflowService.fileAnomalies(fileId, { page: detailPage, page_size: 50 }), enabled: tab === "anomalies" });
  const prediction = useQuery({ queryKey: ["file", fileId, "prediction"], queryFn: () => bankflowService.filePrediction(fileId), enabled: tab === "prediction" });
  const { can } = useAuth();
  const retry = useMutation({ mutationFn: () => bankflowService.retryFile(fileId), onSuccess: () => queryClient.invalidateQueries({ queryKey: ["file", fileId] }) });
  if (file.isPending) return <PageLoader label="Loading file details…" />;
  if (file.isError) return <QueryFailure error={file.error} retry={() => void file.refetch()} />;
  const item = file.data;
  const tabs: DetailTab[] = ["summary", "jobs", "logs", "transactions", "errors", "anomalies", "prediction"];
  const source = tab === "jobs" ? jobs : tab === "logs" ? logs : tab === "transactions" ? transactions : tab === "errors" ? errors : tab === "anomalies" ? anomalies : prediction;
  return <>
    <PageHeader title={item.original_filename} description={<span className="font-mono text-xs">{item.id}</span>} actions={item.can_retry && can("files:retry") ? <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate()}><RotateCw className="size-4" aria-hidden />Retry file</Button> : undefined} />
    {retry.isError && <p role="alert" className="mb-3 text-sm text-destructive">{toApiError(retry.error).message}</p>}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Status" value={item.status.replaceAll("_", " ")} detail={`Stage: ${item.current_stage ?? "—"}`} /><Metric label="Progress" value={`${item.progress_percentage}%`} detail={`${item.valid_record_count} valid · ${item.rejected_record_count} rejected`} /><Metric label="File size" value={`${(item.file_size / 1024 / 1024).toFixed(2)} MB`} detail={item.file_type.toUpperCase()} /><Metric label="Anomalies" value={item.anomaly_count} detail={item.error_summary ?? "No processing error reported"} /></div>
    <div className="mt-7 flex flex-wrap gap-1 border-b">{tabs.map((name) => <button type="button" key={name} onClick={() => { setTab(name); setDetailPage(1); }} className={`border-b-2 px-3 py-2 text-sm capitalize ${tab === name ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground"}`}>{name}</button>)}</div>
    <div className="mt-4">
      {tab === "summary" && <div className="grid gap-3 sm:grid-cols-2"><Metric label="Uploaded" value={dateTime(item.uploaded_at)} /><Metric label="Completed" value={dateTime(item.completed_at)} /><Metric label="Records" value={item.total_records ?? "—"} /><Metric label="Duration" value={item.actual_duration_seconds === null ? "—" : `${item.actual_duration_seconds}s`} detail={item.predicted_duration_seconds === null ? undefined : `Prediction ${item.predicted_duration_seconds}s`} /></div>}
      {tab !== "summary" && source.isPending && <PageLoader />}{tab !== "summary" && source.isError && <QueryFailure error={source.error} retry={() => void source.refetch()} />}
      {tab === "jobs" && jobs.data && <TableFrame><thead><tr>{["Attempt", "Status", "Stage", "Progress", "Started", "Error"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{jobs.data.map((job) => <tr key={job.id}><TextCell>{job.attempt_number}</TextCell><TextCell>{job.status}</TextCell><TextCell>{job.current_stage ?? "—"}</TextCell><TextCell>{job.progress_percentage}%</TextCell><TextCell>{dateTime(job.started_at)}</TextCell><TextCell>{job.error_message ?? "—"}</TextCell></tr>)}</tbody></TableFrame>}
      {tab === "logs" && logs.data && <TableFrame><thead><tr>{["Time", "Level", "Stage", "Message"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{logs.data.map((log) => <tr key={log.id}><TextCell>{dateTime(log.created_at)}</TextCell><TextCell>{log.level}</TextCell><TextCell>{log.stage ?? "—"}</TextCell><TextCell>{log.message}</TextCell></tr>)}</tbody></TableFrame>}
      {tab === "transactions" && transactions.data && <><TableFrame><thead><tr>{["Row", "Transaction", "Account", "Amount", "Currency", "Timestamp", "Type", "Validation"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{transactions.data.items.map((row) => <tr key={row.id}><TextCell>{row.row_number}</TextCell><TextCell>{row.transaction_id}</TextCell><TextCell>{row.account_reference}</TextCell><TextCell>{row.amount}</TextCell><TextCell>{row.currency}</TextCell><TextCell>{row.transaction_timestamp}</TextCell><TextCell>{row.transaction_type}</TextCell><TextCell>{row.validation_status}</TextCell></tr>)}</tbody></TableFrame><Pager page={detailPage} total={transactions.data.total} pageSize={transactions.data.page_size} onChange={setDetailPage} /></>}
      {tab === "errors" && errors.data && <><ValidationTable errors={errors.data.items} /><Pager page={detailPage} total={errors.data.total} pageSize={errors.data.page_size} onChange={setDetailPage} /></>}
      {tab === "anomalies" && anomalies.data && <><AnomalyTable anomalies={anomalies.data.items} /><Pager page={detailPage} total={anomalies.data.total} pageSize={anomalies.data.page_size} onChange={setDetailPage} /></>}
      {tab === "prediction" && prediction.data && <div className="grid gap-3 sm:grid-cols-2"><Metric label="Predicted duration" value={`${prediction.data.predicted_duration_seconds}s`} detail={`Model ${prediction.data.model_version}`} /><Metric label="Estimate range" value={`${prediction.data.lower_bound_seconds ?? "—"}–${prediction.data.upper_bound_seconds ?? "—"}s`} detail={prediction.data.is_fallback ? "Heuristic estimate" : "Model estimate"} /></div>}
      {source.isSuccess && Array.isArray(source.data) && source.data.length === 0 && <EmptyState title={`No ${tab} recorded`} />}
    </div>
  </>;
}

function ValidationTable({ errors }: { errors: ValidationError[] }) {
  if (errors.length === 0) return <EmptyState title="No validation errors" />;
  return <TableFrame><thead><tr>{["File", "Row", "Field", "Error", "Severity", "Suggestion", "Resolution"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{errors.map((error) => { const target = `/resolution/${error.file_id}/${error.id}`; return <tr key={error.id}><TextCell><Link className="text-primary hover:underline" to={target}>{error.filename ?? error.file_id}</Link></TextCell><TextCell>{error.row_number ?? "—"}</TextCell><TextCell>{error.field_name ?? "—"}</TextCell><TextCell><Link className="block rounded-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" to={target}><span className="font-medium text-primary">{error.error_code}</span><span className="mt-1 block text-muted-foreground">{error.error_message}</span></Link></TextCell><TextCell><SeverityBadge severity={error.severity} /></TextCell><TextCell>{error.suggested_value ?? "—"}</TextCell><TextCell>{error.resolution_status === "open" ? <Link className="font-medium text-primary underline underline-offset-2" to={target}>open</Link> : error.resolution_status}</TextCell></tr>; })}</tbody></TableFrame>;
}

export function ValidationPage() {
  const [page, setPage] = useState(1);
  const [severity, setSeverity] = useState<"" | Severity>("");
  const [scope, setScope] = useState<"" | "file" | "record">("");
  const [exportError, setExportError] = useState<string | null>(null);
  const query = useQuery({ queryKey: ["validation", page, severity, scope], queryFn: () => bankflowService.validationErrors({ page, page_size: 25, ...(severity ? { severity } : {}), ...(scope ? { scope } : {}) }) });
  async function exportReport() {
    setExportError(null);
    try {
      const blob = await bankflowService.exportValidationErrors({ ...(severity ? { severity } : {}), ...(scope ? { scope } : {}) });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = "validation-errors.csv"; anchor.click(); URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(toApiError(error).message);
    }
  }
  return <><PageHeader title="Validation reports" description="File and record errors returned by the validation pipeline." actions={<Button variant="outline" size="sm" onClick={() => void exportReport()}><Download className="size-4" aria-hidden />Export CSV</Button>} />
    {exportError && <p role="alert" className="mb-3 text-sm text-destructive">{exportError}</p>}
    <div className="mb-4 flex gap-2"><select className={inputClass} value={severity} onChange={(event) => { setSeverity(event.target.value as "" | Severity); setPage(1); }}><option value="">All severities</option>{["low", "medium", "high", "critical"].map((value) => <option key={value}>{value}</option>)}</select><select className={inputClass} value={scope} onChange={(event) => { setScope(event.target.value as "" | "file" | "record"); setPage(1); }}><option value="">All scopes</option><option value="file">File</option><option value="record">Record</option></select></div>
    {query.isPending ? <PageLoader /> : query.isError ? <QueryFailure error={query.error} retry={() => void query.refetch()} /> : <><ValidationTable errors={query.data.items} /><Pager page={page} total={query.data.total} pageSize={query.data.page_size} onChange={setPage} /></>}
  </>;
}

export function ResolutionPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const { fileId = "", errorId = "" } = useParams();
  const [page, setPage] = useState(1);
  const [draftValue, setDraftValue] = useState("");
  const [resolveOpen, setResolveOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [timestampDate, setTimestampDate] = useState("");
  const [timestampTime, setTimestampTime] = useState("");
  const [timestampZone, setTimestampZone] = useState("UTC");
  const [timestampIssue, setTimestampIssue] = useState<string | null>(null);
  const [reviewConfirmed, setReviewConfirmed] = useState(false);
  const hasSelectedError = Boolean(fileId && errorId);
  const fileQuery = useQuery({ queryKey: ["file", fileId], queryFn: () => bankflowService.getFile(fileId), enabled: Boolean(fileId) });
  const errorQuery = useQuery({ queryKey: ["validation-error", errorId], queryFn: () => bankflowService.validationError(errorId), enabled: Boolean(errorId) });
  const correctionQuery = useQuery({ queryKey: ["corrections", fileId], queryFn: () => bankflowService.corrections({ file_id: fileId || undefined, page_size: 200 }) });
  const diagnosis = useMutation({ mutationFn: () => bankflowService.geminiAnalysis(errorId) });
  const preview = useMutation({ mutationFn: ({ value }: { value: string }) => bankflowService.validateCorrection(errorId, value) });
  const submit = useMutation({
    mutationFn: ({ value, reason: correctionReason, recordId, fieldName, timezone }: { value: string; reason: string; recordId: string; fieldName: string; timezone?: string }) => bankflowService.submitCorrection(errorId, value, correctionReason, { file_id: fileId, record_id: recordId, field_name: fieldName, timezone }),
    onSuccess: (job) => navigate(`/insights?correctionJobId=${job.id}`, { state: { correctionJob: job } }),
  });
  const reject = useMutation({ mutationFn: (id: string) => bankflowService.rejectCorrection(id), onSuccess: async () => {
    await Promise.all([queryClient.invalidateQueries({ queryKey: ["corrections"] }), queryClient.invalidateQueries({ queryKey: ["validation-error", errorId] }), queryClient.invalidateQueries({ queryKey: ["validation"] }), queryClient.invalidateQueries({ queryKey: ["dashboard"] })]);
  } });
  const selectedError = errorQuery.data;
  const matchingCorrection = correctionQuery.data?.items.find((item) => item.validation_error_id === errorId) ?? null;
  const correctionHistory = useQuery({
    queryKey: ["correction-history", matchingCorrection?.id],
    queryFn: () => bankflowService.correctionHistory(matchingCorrection!.id),
    enabled: Boolean(matchingCorrection?.id) && can("audit:view"),
  });
  useEffect(() => {
    setDraftValue(selectedError?.suggested_value ?? "");
    const parts = timestampParts(selectedError?.original_value ?? matchingCorrection?.original_value);
    setTimestampDate(parts.date);
    setTimestampTime(parts.time);
    setTimestampZone("UTC");
    setResolveOpen(false);
    setReason("");
    setTimestampIssue(null);
    setReviewConfirmed(false);
  }, [errorId, selectedError?.id, selectedError?.original_value, selectedError?.suggested_value]);
  useEffect(() => {
    if (!resolveOpen && !selectedError?.suggested_value && matchingCorrection) {
      setDraftValue(matchingCorrection.suggested_value);
    }
  }, [matchingCorrection?.id, matchingCorrection?.suggested_value, resolveOpen, selectedError?.suggested_value]);
  const timestampMode = selectedError?.error_code === "FUTURE_TIMESTAMP" && selectedError.field_name === "transaction_timestamp";
  let submittedValue = draftValue.trim();
  let timestampDraftError: string | null = null;
  if (timestampMode && resolveOpen) {
    try {
      submittedValue = correctedUtcTimestamp(timestampDate, timestampTime, timestampZone);
      if (Temporal.Instant.compare(Temporal.Instant.from(submittedValue), Temporal.Now.instant().add({ hours: 24 })) > 0) {
        timestampDraftError = "The timestamp is more than 24 hours in the future; the validator will reject it.";
      }
    } catch (error) {
      timestampDraftError = error instanceof Error ? error.message : "Enter a valid corrected timestamp.";
    }
  }

  if (hasSelectedError) {
    if (fileQuery.isPending || errorQuery.isPending) return <PageLoader label="Loading selected validation error…" />;
    if (fileQuery.isError) return <QueryFailure error={fileQuery.error} retry={() => void fileQuery.refetch()} />;
    if (errorQuery.isError) return <QueryFailure error={errorQuery.error} retry={() => void errorQuery.refetch()} />;
    if (!selectedError) return <EmptyState title="Validation error not found" description="This error may have been removed or the link may be out of date." />;
    const actionable = selectedError.resolution_status !== "resolved" && selectedError.resolution_status !== "rejected";
    const busy = preview.isPending || submit.isPending || reject.isPending;
    const aiSuggestion = diagnosis.data?.analysis?.suggested_correction;
    const previewMatchesDraft = preview.data?.valid && preview.variables?.value === submittedValue;
    const actionError = diagnosis.error ?? preview.error ?? submit.error ?? reject.error;

    return <>
      <PageHeader title={`Resolution Centre · ${fileQuery.data.original_filename}`} description="Review the exact validation record and submit only values accepted by deterministic validation." actions={<Button asChild size="sm" variant="outline"><Link to="/validation"><ArrowLeft className="size-4" aria-hidden />Back to Validation Reports</Link></Button>} />
      {actionError && <p role="alert" className="mb-3 text-sm text-destructive">{toApiError(actionError).message}</p>}
      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Metric label="Resolution status" value={selectedError.resolution_status} />
        <Metric label="Severity" value={selectedError.severity} />
        <Metric label="Row" value={selectedError.row_number ?? "File level"} />
        <Metric label="Field" value={selectedError.field_name ?? "—"} />
        <Metric label="Record ID" value={selectedError.record_id ?? "—"} />
      </div>
      <section className="mb-5 space-y-3 rounded-lg border bg-card p-4">
        <h3 className="font-semibold">Validation error</h3>
        <p><span className="font-medium">{selectedError.error_code}</span> · {selectedError.error_message}</p>
        <p className="text-sm text-muted-foreground">Original value: <span className="font-mono text-foreground">{selectedError.original_value ?? "—"}</span></p>
        <p className="text-sm text-muted-foreground">The deterministic validator is authoritative. Gemini recommendations never change the file or database by themselves.</p>
      </section>

      {selectedError.scope === "record" && actionable && !resolveOpen && <Button onClick={() => setResolveOpen(true)}>Resolve Issue</Button>}

      {selectedError.scope === "file" ? <div className="space-y-5">
        <section className="rounded-lg border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">AI diagnosis</h3><Button variant="outline" disabled={diagnosis.isPending} onClick={() => diagnosis.mutate()}><BrainCircuit className="size-4" aria-hidden />{diagnosis.isPending ? "Analyzing…" : "Suggest Correction with AI"}</Button></div>
          {diagnosis.isPending && <p role="status" className="mt-3 text-sm text-muted-foreground">Gemini is reviewing sanitized schema-error context…</p>}
          {diagnosis.isError && <div className="mt-3"><ErrorState error={diagnosis.error} onRetry={() => diagnosis.mutate()} /></div>}
          {diagnosis.data?.status !== "ok" && diagnosis.data?.message && <p role="alert" className="mt-3 text-sm text-destructive">{diagnosis.data.message} Corrected-file upload remains available.</p>}
          {diagnosis.data?.analysis && <div className="mt-4 space-y-3"><p>{diagnosis.data.analysis.explanation}</p><p className="text-sm"><span className="font-medium">Root cause:</span> {diagnosis.data.analysis.likely_cause}</p><p className="text-sm"><span className="font-medium">Why validation failed:</span> {diagnosis.data.analysis.why_validation_failed}</p><p className="text-sm"><span className="font-medium">Potential impact:</span> {diagnosis.data.analysis.potential_impact}</p><ol className="list-inside list-decimal text-sm">{diagnosis.data.analysis.recommended_resolution_steps.map((step) => <li key={step}>{step}</li>)}</ol><p className="text-xs text-muted-foreground">Confidence {(diagnosis.data.analysis.confidence * 100).toFixed(0)}% · manual review required: {String(diagnosis.data.analysis.human_review_required)}</p></div>}
        </section>
        <section className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-4">
          <h3 className="font-semibold">File-level correction required</h3>
          <p className="my-2 text-sm text-muted-foreground">This issue cannot be fixed by editing one cell. Correct the file schema and upload a new file; the original upload remains unchanged.</p>
          {selectedError.expected_columns.length > 0 && <div className="my-3"><p className="text-sm font-medium">Expected columns</p><p className="mt-1 font-mono text-xs">{selectedError.expected_columns.join(", ")}</p><p className="mt-2 text-sm">The validation message above identifies the columns missing from this upload.</p></div>}
          <Button asChild><Link to="/upload" state={{ correctionFileId: fileId, correctionFileName: fileQuery.data.original_filename, correctionCode: selectedError.error_code }}><FileUp className="size-4" aria-hidden />Upload corrected file</Link></Button>
        </section>
      </div> : <div className="space-y-5">
        <section className="rounded-lg border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">AI diagnosis</h3><Button variant="outline" disabled={diagnosis.isPending} onClick={() => diagnosis.mutate()}><BrainCircuit className="size-4" aria-hidden />{diagnosis.isPending ? "Analyzing…" : "Suggest Correction with AI"}</Button></div>
          {diagnosis.isPending && <p className="mt-3 text-sm text-muted-foreground" role="status">Gemini is reviewing sanitized error context…</p>}
          {diagnosis.isError && <div className="mt-3"><ErrorState error={diagnosis.error} onRetry={() => diagnosis.mutate()} /></div>}
          {diagnosis.data?.status !== "ok" && diagnosis.data?.message && <p role="alert" className="mt-3 text-sm text-destructive">{diagnosis.data.message} Manual correction remains available.</p>}
          {diagnosis.data?.analysis && <div className="mt-4 space-y-4">
            <p>{diagnosis.data.analysis.explanation}</p>
            <div className="grid gap-4 md:grid-cols-2"><div><p className="text-xs font-medium uppercase text-muted-foreground">Root cause</p><p className="mt-1 text-sm">{diagnosis.data.analysis.likely_cause}</p></div><div><p className="text-xs font-medium uppercase text-muted-foreground">Why validation failed</p><p className="mt-1 text-sm">{diagnosis.data.analysis.why_validation_failed}</p></div><div><p className="text-xs font-medium uppercase text-muted-foreground">Potential impact</p><p className="mt-1 text-sm">{diagnosis.data.analysis.potential_impact}</p></div><div><p className="text-xs font-medium uppercase text-muted-foreground">Affected record</p><p className="mt-1 text-sm">{fileQuery.data.original_filename} · row {selectedError.row_number ?? "file"} · {selectedError.field_name ?? "schema"}</p></div></div>
            <div><p className="text-xs font-medium uppercase text-muted-foreground">Recommended steps</p><ol className="mt-1 list-inside list-decimal text-sm">{diagnosis.data.analysis.recommended_resolution_steps.map((step) => <li key={step}>{step}</li>)}</ol></div>
            <p className="text-xs text-muted-foreground">Confidence {(diagnosis.data.analysis.confidence * 100).toFixed(0)}% · manual review required: {String(diagnosis.data.analysis.human_review_required)} · AI is advisory</p>
            {selectedError.error_code === "FUTURE_TIMESTAMP" && <p className="rounded-md bg-muted px-3 py-2 text-sm">Gemini cannot know the transaction’s true source time. Verify it with the source system and enter the corrected timestamp manually.</p>}
          </div>}
        </section>

        {resolveOpen && <section className="space-y-4 rounded-lg border bg-card p-4">
          <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold">Manual correction</h3><p className="mt-1 text-sm text-muted-foreground">Review the source value, enter a correction, validate it, then confirm before submission.</p></div><Button variant="ghost" size="sm" disabled={busy} onClick={() => { setResolveOpen(false); setDraftValue(selectedError.suggested_value ?? ""); const original = timestampParts(selectedError.original_value); setTimestampDate(original.date); setTimestampTime(original.time); setTimestampZone("UTC"); setReason(""); setTimestampIssue(null); setReviewConfirmed(false); preview.reset(); }}>Cancel</Button></div>
          {matchingCorrection && <p className="text-sm text-muted-foreground">Rule-based suggestion: <span className="font-medium text-foreground">{matchingCorrection.suggested_value}</span> ({matchingCorrection.method}, {(matchingCorrection.confidence_score * 100).toFixed(0)}% confidence).</p>}
          {aiSuggestion && <div className="rounded-md border p-3"><p className="text-sm">AI proposed <span className="font-mono font-medium">{aiSuggestion}</span></p><p className="mt-1 text-xs text-muted-foreground">{diagnosis.data?.analysis?.explanation}</p><Button className="mt-3" size="sm" variant="outline" disabled={!actionable || busy} onClick={() => { setDraftValue(aiSuggestion); preview.reset(); setReviewConfirmed(false); }}><Check className="size-4" aria-hidden />Accept AI Suggestion</Button></div>}
          {timestampMode ? <div className="space-y-3 rounded-md border p-3">
            <div className="grid gap-3 sm:grid-cols-2"><div className="rounded-md bg-muted p-3"><p className="text-xs font-medium uppercase text-muted-foreground">Original value</p><p className="mt-1 font-mono text-sm">{selectedError.original_value ?? "—"}</p></div><div className="rounded-md bg-muted p-3"><p className="text-xs font-medium uppercase text-muted-foreground">Corrected value (UTC)</p><p className="mt-1 break-all font-mono text-sm">{submittedValue || "Enter a date and time"}</p></div></div>
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="block text-sm font-medium">Corrected date<input className={`${inputClass} mt-1 block w-full`} type="date" value={timestampDate} disabled={!actionable || busy || !can("corrections:review")} onChange={(event) => { setTimestampDate(event.target.value); preview.reset(); setReviewConfirmed(false); setTimestampIssue(null); }} /></label>
              <label className="block text-sm font-medium">Corrected time<input className={`${inputClass} mt-1 block w-full`} type="time" step="1" value={timestampTime} disabled={!actionable || busy || !can("corrections:review")} onChange={(event) => { setTimestampTime(event.target.value); preview.reset(); setReviewConfirmed(false); setTimestampIssue(null); }} /></label>
              <label className="block text-sm font-medium">Timezone<select className={`${inputClass} mt-1 block w-full`} value={timestampZone} disabled={!actionable || busy || !can("corrections:review")} onChange={(event) => { setTimestampZone(event.target.value); preview.reset(); setReviewConfirmed(false); setTimestampIssue(null); }}>{TIME_ZONES.map((zone) => <option key={zone} value={zone}>{zone}</option>)}</select></label>
            </div>
            {(timestampIssue ?? timestampDraftError) && <p role="alert" className="text-sm text-destructive">{timestampIssue ?? timestampDraftError}</p>}
          </div> : <label className="block text-sm font-medium">Corrected {selectedError.field_name ?? "value"}<input className={`${inputClass} mt-2 block w-full`} value={draftValue} disabled={!actionable || busy || !can("corrections:review")} onChange={(event) => { setDraftValue(event.target.value); preview.reset(); setReviewConfirmed(false); }} /></label>}

          <label className="block text-sm font-medium">Reason for correction<textarea className="mt-2 block min-h-20 w-full rounded-md border bg-background px-3 py-2 text-sm" maxLength={500} value={reason} disabled={!actionable || busy || !can("corrections:review")} onChange={(event) => { setReason(event.target.value); setReviewConfirmed(false); }} placeholder="Record the source or verification used to justify this correction." /></label>
          {preview.data && <p role="status" className={`text-sm ${previewMatchesDraft ? "text-emerald-700" : "text-destructive"}`}>{previewMatchesDraft ? preview.data.message : preview.variables?.value !== submittedValue ? "Value changed; run deterministic validation again before submitting." : preview.data.message}</p>}
          {preview.isError && <p role="alert" className="text-sm text-destructive">{toApiError(preview.error).message}</p>}
          <div className="flex flex-wrap gap-2">
            {can("corrections:review") && <Button variant="outline" disabled={!actionable || busy || (timestampMode ? Boolean(timestampDraftError) : !draftValue.trim())} onClick={() => { setReviewConfirmed(false); if (timestampMode && timestampDraftError) { setTimestampIssue(timestampDraftError); return; } setTimestampIssue(null); preview.mutate({ value: submittedValue }); }}>{preview.isPending ? "Validating…" : "Validate Correction"}</Button>}
            {can("corrections:review") && matchingCorrection?.status === "pending" && actionable && <Button variant="outline" disabled={busy} onClick={() => reject.mutate(matchingCorrection.id)}>Reject Suggestion</Button>}
          </div>
          {previewMatchesDraft && <div className="space-y-3 rounded-md border border-emerald-600/30 bg-emerald-600/5 p-3">
            <p className="text-sm font-medium">Review before submission</p>
            <p className="text-sm">{selectedError.field_name}: <span className="font-mono">{submittedValue}</span></p>
            <p className="text-sm">Reason: {reason.trim() || "Not provided"}</p>
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={reviewConfirmed} disabled={!reason.trim() || !can("corrections:review")} onChange={(event) => setReviewConfirmed(event.target.checked)} /><span>I verified this value against the source and confirm the correction.</span></label>
            {can("corrections:review") && <Button disabled={!actionable || busy || !reviewConfirmed || !reason.trim() || !selectedError.record_id || !selectedError.field_name} onClick={() => submit.mutate({ value: submittedValue, reason: reason.trim(), recordId: selectedError.record_id!, fieldName: selectedError.field_name!, timezone: timestampMode ? timestampZone : undefined })}>{submit.isPending ? "Saving…" : "Save & Revalidate"}</Button>}
          </div>}
          {!can("corrections:review") && <p className="text-sm text-muted-foreground">Review permission is required to validate or submit corrections.</p>}
        </section>}
        {matchingCorrection && can("audit:view") && <section className="rounded-lg border bg-card p-4">
          <h3 className="font-semibold">Correction history</h3>
          {correctionHistory.isPending ? <PageLoader label="Loading correction history…" /> : correctionHistory.isError ? <QueryFailure error={correctionHistory.error} retry={() => void correctionHistory.refetch()} /> : correctionHistory.data.items.length === 0 ? <p className="mt-2 text-sm text-muted-foreground">No audit events for this correction yet.</p> : <ol className="mt-3 divide-y">{correctionHistory.data.items.map((entry) => <li key={entry.id} className="py-3 first:pt-0 last:pb-0"><div className="flex flex-wrap justify-between gap-2"><p className="text-sm font-medium">{entry.action.replaceAll(".", " ")}</p><time className="text-xs text-muted-foreground">{dateTime(entry.created_at)}</time></div><p className="mt-1 text-xs text-muted-foreground">{entry.user_email ?? "System"}</p>{typeof entry.details.reason === "string" && <p className="mt-2 text-sm">Reason: {entry.details.reason}</p>}</li>)}</ol>}
        </section>}
      </div>}
    </>;
  }

  return <><PageHeader title="Resolution Centre" description="Review deterministic and human-proposed corrections before submission." />
    {correctionQuery.isPending ? <PageLoader /> : correctionQuery.isError ? <QueryFailure error={correctionQuery.error} retry={() => void correctionQuery.refetch()} /> : correctionQuery.data.items.length === 0 ? <EmptyState title="No pending suggestions" description="Validation errors appear here when a correction needs review." /> : <><TableFrame><thead><tr>{["File", "Field", "Original", "Suggested", "Confidence", "Method", "Review"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{correctionQuery.data.items.map((item) => <tr key={item.id}><TextCell><Link className="text-primary hover:underline" to={`/resolution/${item.file_id}/${item.validation_error_id}`}>{item.file_id}</Link></TextCell><TextCell>{item.field_name}</TextCell><TextCell>{item.original_value ?? "—"}</TextCell><TextCell>{item.suggested_value}</TextCell><TextCell>{Math.round(item.confidence_score * 100)}%</TextCell><TextCell>{item.method}</TextCell><TextCell>{can("corrections:review") ? <Button asChild size="sm"><Link to={`/resolution/${item.file_id}/${item.validation_error_id}`}>Review</Link></Button> : <span className="text-muted-foreground">Review access required</span>}</TextCell></tr>)}</tbody></TableFrame><Pager page={page} total={correctionQuery.data.total} pageSize={correctionQuery.data.page_size} onChange={setPage} /></>}
  </>;
}

function AnomalyTable({ anomalies, onReview }: { anomalies: Anomaly[]; onReview?: (input: { id: string; status: Anomaly["review_status"] }) => void }) {
  if (anomalies.length === 0) return <EmptyState title="No anomalies found" description="Anomaly reports appear here after processing." />;
  return <TableFrame><thead><tr>{["File", "Row", "Type", "Severity", "Score", "Explanation", "Review"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{anomalies.map((anomaly) => <tr key={anomaly.id}><TextCell><Link className="text-primary hover:underline" to={`/monitoring/${anomaly.file_id}`}>{anomaly.filename ?? anomaly.file_id}</Link></TextCell><TextCell>{anomaly.row_number ?? "—"}</TextCell><TextCell>{anomaly.anomaly_type}</TextCell><TextCell><SeverityBadge severity={anomaly.severity} /></TextCell><TextCell>{anomaly.anomaly_score.toFixed(3)}</TextCell><TextCell><span>{anomaly.explanation}</span><span className="mt-1 block text-xs text-muted-foreground">{anomaly.recommended_action}</span></TextCell><TextCell>{onReview && anomaly.review_status === "pending" ? <div className="flex flex-wrap gap-1">{(["reviewed", "dismissed", "escalated"] as const).map((status) => <Button key={status} size="sm" variant="outline" onClick={() => onReview({ id: anomaly.id, status })}>{status}</Button>)}</div> : anomaly.review_status}</TextCell></tr>)}</tbody></TableFrame>;
}

export function InsightsPage() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const correctionJobId = searchParams.get("correctionJobId");
  const initialJob = (useLocation().state as { correctionJob?: CorrectionJob } | null)?.correctionJob;
  const job = useQuery({
    queryKey: ["correction-job", correctionJobId],
    queryFn: () => bankflowService.correctionJob(correctionJobId!),
    enabled: Boolean(correctionJobId),
    initialData: initialJob?.id === correctionJobId ? initialJob : undefined,
    refetchInterval: (query) => query.state.data?.status === "completed" || query.state.data?.status === "failed" ? false : 750,
  });
  const retryJob = useMutation({
    mutationFn: (jobId: string) => bankflowService.retryCorrectionJob(jobId),
    onSuccess: (nextJob) => navigate(`/insights?correctionJobId=${nextJob.id}`, { replace: true, state: { correctionJob: nextJob } }),
  });
  const anomalies = useQuery({ queryKey: ["anomalies", page], queryFn: () => bankflowService.anomalies({ page, page_size: 25 }) });
  const models = useQuery({ queryKey: ["models"], queryFn: () => bankflowService.models() });
  const review = useMutation({ mutationFn: ({ id, status }: { id: string; status: Anomaly["review_status"] }) => bankflowService.reviewAnomaly(id, status), onSuccess: () => client.invalidateQueries({ queryKey: ["anomalies"] }) });
  useEffect(() => {
    const current = job.data;
    if (!current || current.status !== "completed") return;
    void Promise.all([
      client.invalidateQueries({ queryKey: ["dashboard"] }),
      client.invalidateQueries({ queryKey: ["files"] }),
      client.invalidateQueries({ queryKey: ["validation"] }),
      client.invalidateQueries({ queryKey: ["validation-error", current.validation_error_id] }),
      client.invalidateQueries({ queryKey: ["corrections"] }),
      client.invalidateQueries({ queryKey: ["anomalies"] }),
      client.invalidateQueries({ queryKey: ["analytics"] }),
    ]).then(() => navigate("/overview", { replace: true, state: { successMessage: "Correction validated, saved, and reprocessed. Overview metrics were refreshed." } }));
  }, [client, job.data, navigate]);

  return <><PageHeader title="AI insights" description="Deterministic correction validation, processing jobs, and ML anomaly analysis." />
    {correctionJobId && <section className="mb-8 rounded-lg border bg-card p-4" aria-live="polite">
      <h3 className="font-semibold">Correction processing</h3>
      {job.isPending ? <PageLoader label="Loading correction job…" /> : job.isError ? <QueryFailure error={job.error} retry={() => void job.refetch()} /> : job.data && <div className="mt-3 space-y-3">
        <p className="text-sm">Job <span className="font-mono">{job.data.id}</span></p>
        <p className="text-sm">File <Link className="text-primary underline" to={`/monitoring/${job.data.file_id}`}>{job.data.file_id}</Link> · correction <span className="font-mono">{job.data.correction_id}</span></p>
        <div><div className="mb-1 flex justify-between text-sm"><span>{job.data.current_stage?.replaceAll("_", " ") ?? job.data.status}</span><span>{job.data.progress_percentage}%</span></div><progress className="h-2 w-full accent-primary" max={100} value={job.data.progress_percentage} /></div>
        <div className="grid gap-3 sm:grid-cols-3"><Metric label="Deterministic validation" value={job.data.validation_result} /><Metric label="ML anomaly analysis" value={job.data.anomaly_analysis_result} /><Metric label="Gemini" value="Advisory only" detail="Not authoritative for validation or persistence" /></div>
        <p className="text-sm text-muted-foreground">{job.data.valid_record_count} valid · {job.data.rejected_record_count} rejected · {job.data.anomaly_count} anomalies. Other errors in the file remain open or rejected as recorded.</p>
        {job.data.status === "failed" && <div className="space-y-3"><p role="alert" className="text-sm text-destructive">{job.data.error_message ?? "Correction processing failed."}</p>{job.data.current_stage === "analysis_failed" ? <Button disabled={retryJob.isPending} onClick={() => retryJob.mutate(job.data.id)}><RotateCw className="size-4" aria-hidden />{retryJob.isPending ? "Retrying…" : "Retry anomaly analysis"}</Button> : <Button asChild variant="outline"><Link to={`/resolution/${job.data.file_id}/${job.data.validation_error_id}`}>Return to correction</Link></Button>}</div>}
      </div>}
      {retryJob.isError && <p role="alert" className="mt-3 text-sm text-destructive">{toApiError(retryJob.error).message}</p>}
    </section>}
    <h3 className="mb-3 text-base font-semibold">Model status</h3>{models.isPending ? <PageLoader /> : models.isError ? <QueryFailure error={models.error} retry={() => void models.refetch()} /> : <div className="mb-8 grid gap-3 lg:grid-cols-3">{models.data.map((model) => <div key={model.model_name} className="rounded-lg border bg-card p-4"><div className="flex justify-between gap-2"><h4 className="font-medium">{model.model_name.replaceAll("_", " ")}</h4><span className="text-xs capitalize text-muted-foreground">{model.status.replaceAll("_", " ")}</span></div><p className="mt-2 text-sm text-muted-foreground">{model.message ?? "No additional status details."}</p><p className="mt-3 text-xs text-muted-foreground">{number.format(model.training_samples)} training samples · {model.version ?? "No version"}</p></div>)}</div>}
    <PageHeader title="Anomaly review" />{review.isError && <p role="alert" className="mb-3 text-sm text-destructive">{toApiError(review.error).message}</p>}
    {anomalies.isPending ? <PageLoader /> : anomalies.isError ? <QueryFailure error={anomalies.error} retry={() => void anomalies.refetch()} /> : <><AnomalyTable anomalies={anomalies.data.items} onReview={can("corrections:review") ? (input) => review.mutate(input) : undefined} /><Pager page={page} total={anomalies.data.total} pageSize={anomalies.data.page_size} onChange={setPage} /></>}
  </>;
}

export function AnalyticsPage() {
  const throughput = useQuery({ queryKey: ["analytics", "throughput"], queryFn: () => bankflowService.throughput(14) });
  const durations = useQuery({ queryKey: ["analytics", "durations"], queryFn: () => bankflowService.durations(30) });
  const errors = useQuery({ queryKey: ["analytics", "errors"], queryFn: () => bankflowService.errorBreakdown() });
  return <><PageHeader title="Processing analytics" description="Throughput, observed durations, and validation error distribution." />
    {throughput.isPending ? <PageLoader /> : throughput.isError ? <QueryFailure error={throughput.error} retry={() => void throughput.refetch()} /> : <section className="mb-8 rounded-lg border bg-card p-4"><h3 className="mb-4 font-semibold">Daily throughput</h3><div className="h-72 min-w-0"><ResponsiveContainer width="100%" height="100%"><BarChart data={throughput.data}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="date" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="files_completed" name="Completed" fill="hsl(var(--chart-2))" /><Bar dataKey="files_failed" name="Failed" fill="hsl(var(--destructive))" /></BarChart></ResponsiveContainer></div></section>}
    {durations.isPending ? <PageLoader /> : durations.isError ? <QueryFailure error={durations.error} retry={() => void durations.refetch()} /> : <section className="mb-8 rounded-lg border bg-card p-4"><h3 className="mb-4 font-semibold">Observed processing duration</h3>{durations.data.length === 0 ? <EmptyState title="No completed durations yet" /> : <div className="h-72 min-w-0"><ResponsiveContainer width="100%" height="100%"><BarChart data={durations.data}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="filename" hide /><YAxis /><Tooltip /><Bar dataKey="actual_seconds" name="Actual seconds" fill="hsl(var(--chart-1))" /><Bar dataKey="predicted_seconds" name="Predicted seconds" fill="hsl(var(--chart-3))" /></BarChart></ResponsiveContainer></div>}</section>}
    {errors.isPending ? <PageLoader /> : errors.isError ? <QueryFailure error={errors.error} retry={() => void errors.refetch()} /> : <div className="grid gap-5 lg:grid-cols-2"><section><h3 className="mb-3 font-semibold">Errors by code</h3><TableFrame><thead><tr><th className={cellClass}>Code</th><th className={cellClass}>Count</th></tr></thead><tbody>{errors.data.by_code.map((row) => <tr key={row.error_code}><TextCell>{row.error_code}</TextCell><TextCell>{row.count}</TextCell></tr>)}</tbody></TableFrame></section><section><h3 className="mb-3 font-semibold">Errors by severity</h3><TableFrame><thead><tr><th className={cellClass}>Severity</th><th className={cellClass}>Count</th></tr></thead><tbody>{errors.data.by_severity.map((row) => <tr key={row.severity}><TextCell>{row.severity}</TextCell><TextCell>{row.count}</TextCell></tr>)}</tbody></TableFrame></section></div>}
  </>;
}

export function AuditPage() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const query = useQuery({ queryKey: ["audit", page, action], queryFn: () => bankflowService.auditLogs({ page, page_size: 25, action: action || undefined }) });
  return <><PageHeader title="Audit logs" description="Audited actions returned by the backend." /><form className="mb-4 flex gap-2" onSubmit={(event) => { event.preventDefault(); setPage(1); }}><Input className="max-w-sm" placeholder="Filter exact action, e.g. file.retry" value={action} onChange={(event) => setAction(event.target.value)} /></form>
    {query.isPending ? <PageLoader /> : query.isError ? <QueryFailure error={query.error} retry={() => void query.refetch()} /> : query.data.items.length === 0 ? <EmptyState title="No audit entries" /> : <><TableFrame><thead><tr>{["Time", "Actor", "Action", "Entity", "Details"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{query.data.items.map((log) => <tr key={log.id}><TextCell>{dateTime(log.created_at)}</TextCell><TextCell>{log.user_email ?? "System"}</TextCell><TextCell>{log.action}</TextCell><TextCell>{log.entity_type}{log.entity_id ? <span className="mt-1 block font-mono text-xs">{log.entity_id}</span> : ""}</TextCell><TextCell><pre className="max-w-sm whitespace-pre-wrap break-words text-xs">{JSON.stringify(log.details)}</pre></TextCell></tr>)}</tbody></TableFrame><Pager page={page} total={query.data.total} pageSize={query.data.page_size} onChange={setPage} /></>}
  </>;
}

export function SettingsPage() {
  const { can } = useAuth();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["settings"], queryFn: () => bankflowService.settings() });
  const [settings, setSettings] = useState<Pick<SystemSettings, "max_retries" | "anomaly_contamination"> | null>(null);
  const mutation = useMutation({ mutationFn: (values: Pick<SystemSettings, "max_retries" | "anomaly_contamination">) => bankflowService.updateSettings(values), onSuccess: (data) => { setSettings(data); return client.invalidateQueries({ queryKey: ["settings"] }); } });
  if (query.isPending) return <PageLoader label="Loading system settings…" />;
  if (query.isError) return <QueryFailure error={query.error} retry={() => void query.refetch()} />;
  const current = settings ?? query.data;
  const editable = can("settings:manage");
  function save(event: FormEvent) { event.preventDefault(); mutation.mutate(current); }
  return <><PageHeader title="System settings" description="Runtime limits and processing controls configured by the backend." />
    {mutation.isError && <p role="alert" className="mb-3 text-sm text-destructive">{toApiError(mutation.error).message}</p>}
    {mutation.isSuccess && <p role="status" className="mb-3 text-sm text-success">Settings updated.</p>}
    <form className="max-w-2xl space-y-5" onSubmit={save}>
      <label className="block text-sm font-medium">Maximum retries<input className={`${inputClass} mt-2 block w-full`} type="number" min={0} max={10} value={current.max_retries} disabled={!editable} onChange={(event) => setSettings({ ...current, max_retries: Number(event.target.value) })} /></label>
      <label className="block text-sm font-medium">Anomaly contamination<input className={`${inputClass} mt-2 block w-full`} type="number" min={0.005} max={0.25} step={0.005} value={current.anomaly_contamination} disabled={!editable} onChange={(event) => setSettings({ ...current, anomaly_contamination: Number(event.target.value) })} /></label>
      <div className="grid gap-3 sm:grid-cols-3"><Metric label="Max file size" value={`${query.data.max_file_size_mb} MB`} /><Metric label="Files per batch" value={query.data.max_files_per_batch} /><Metric label="Worker concurrency" value={query.data.worker_concurrency} /></div>
      {editable ? <Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? "Saving…" : "Save settings"}</Button> : <p className="text-sm text-muted-foreground">Only an administrator can change system settings.</p>}
    </form>
  </>;
}

const TIME_ZONES = ["UTC", "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles", "Europe/London", "Europe/Paris", "Asia/Kolkata", "Asia/Tokyo", "Australia/Sydney"];

function timestampParts(value: string | null | undefined): { date: string; time: string } {
  if (!value) return { date: "", time: "" };
  try {
    let instant: Temporal.Instant;
    try {
      instant = Temporal.Instant.from(value);
    } catch {
      instant = Temporal.PlainDateTime.from(value).toZonedDateTime("UTC").toInstant();
    }
    const utc = instant.toZonedDateTimeISO("UTC");
    return { date: utc.toPlainDate().toString(), time: `${utc.hour.toString().padStart(2, "0")}:${utc.minute.toString().padStart(2, "0")}:${utc.second.toString().padStart(2, "0")}` };
  } catch {
    return { date: "", time: "" };
  }
}

function correctedUtcTimestamp(date: string, time: string, timeZone: string): string {
  if (!date || !time) throw new Error("Enter both a correction date and time.");
  let localTime: Temporal.PlainTime;
  try {
    localTime = Temporal.PlainTime.from(time);
  } catch {
    throw new Error("Enter a valid time.");
  }
  let instant: Temporal.Instant;
  try {
    const localDate = Temporal.PlainDate.from(date);
    instant = Temporal.ZonedDateTime.from({
      timeZone,
      year: localDate.year,
      month: localDate.month,
      day: localDate.day,
      hour: localTime.hour,
      minute: localTime.minute,
      second: localTime.second,
    }, { disambiguation: "reject" }).toInstant();
  } catch {
    throw new Error("That local date and time is invalid or ambiguous in the selected timezone.");
  }
  return instant.toString({ smallestUnit: "second" });
}