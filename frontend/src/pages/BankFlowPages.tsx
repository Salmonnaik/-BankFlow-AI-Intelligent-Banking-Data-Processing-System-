import { useDeferredValue, useState, type FormEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download, RotateCw, UploadCloud } from "lucide-react";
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
import type { Anomaly, Severity, SystemSettings, ValidationError } from "@/types";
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
  const summary = useQuery({ queryKey: ["dashboard"], queryFn: () => bankflowService.dashboard(), refetchInterval: 15_000 });
  const recent = useQuery({ queryKey: ["files", "recent"], queryFn: () => bankflowService.listFiles({ page: 1, page_size: 5, sort: "-uploaded_at" }), refetchInterval: 15_000 });
  if (summary.isPending) return <PageLoader label="Loading operational summary…" />;
  if (summary.isError) return <QueryFailure error={summary.error} retry={() => void summary.refetch()} />;
  const data = summary.data;
  return <>
    <PageHeader title="Operational overview" description="Current processing activity and outcomes from the BankFlow API." />
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Files processed" value={number.format(data.files_processed)} detail={data.success_rate === null ? "No completed files yet" : `${data.success_rate}% success rate`} />
      <Metric label="In progress" value={number.format(data.files_processing)} detail={`${number.format(data.files_queued)} queued`} />
      <Metric label="Failed or quarantined" value={number.format(data.files_failed)} />
      <Metric label="Rejected records" value={number.format(data.rejected_records)} detail={`${number.format(data.files_with_anomalies)} files with anomalies`} />
    </div>
    <div className="mt-8"><PageHeader title="Recent files" actions={<Button asChild size="sm" variant="outline"><Link to="/monitoring">View monitoring</Link></Button>} />
      {recent.isError ? <QueryFailure error={recent.error} retry={() => void recent.refetch()} /> : recent.isPending ? <PageLoader /> : recent.data.items.length === 0 ? <EmptyState title="No files submitted yet" description="Uploaded batches will appear here as soon as the API registers them." /> :
        <TableFrame><thead><tr>{["File", "Status", "Progress", "Records", "Uploaded"].map((heading) => <th key={heading} className={cellClass}>{heading}</th>)}</tr></thead><tbody>{recent.data.items.map((file) => <tr key={file.id}><TextCell><Link className="font-medium text-primary hover:underline" to={`/monitoring/${file.id}`}>{file.original_filename}</Link><span className="mt-1 block font-mono text-xs text-muted-foreground">{file.id}</span></TextCell><TextCell><StatusBadge status={file.status} /></TextCell><TextCell>{Math.round(file.progress_percentage)}%</TextCell><TextCell>{file.valid_record_count} valid / {file.rejected_record_count} rejected</TextCell><TextCell>{dateTime(file.uploaded_at)}</TextCell></tr>)}</tbody></TableFrame>}
    </div>
  </>;
}

export function UploadPage() {
  const queryClient = useQueryClient();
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
  return <TableFrame><thead><tr>{["File", "Row", "Field", "Error", "Severity", "Suggestion", "Resolution"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{errors.map((error) => <tr key={error.id}><TextCell><Link className="text-primary hover:underline" to={`/monitoring/${error.file_id}`}>{error.filename ?? error.file_id}</Link></TextCell><TextCell>{error.row_number ?? "—"}</TextCell><TextCell>{error.field_name ?? "—"}</TextCell><TextCell><span className="font-medium">{error.error_code}</span><span className="mt-1 block text-muted-foreground">{error.error_message}</span></TextCell><TextCell><SeverityBadge severity={error.severity} /></TextCell><TextCell>{error.suggested_value ?? "—"}</TextCell><TextCell>{error.resolution_status}</TextCell></tr>)}</tbody></TableFrame>;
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
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const query = useQuery({ queryKey: ["corrections", page], queryFn: () => bankflowService.corrections({ page, page_size: 25, status: "pending" }) });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["corrections"] });
  const approve = useMutation({ mutationFn: (id: string) => bankflowService.approveCorrection(id), onSuccess: invalidate });
  const reject = useMutation({ mutationFn: (id: string) => bankflowService.rejectCorrection(id), onSuccess: invalidate });
  const actionError = approve.error ?? reject.error;
  return <><PageHeader title="Resolution Centre" description="Review suggested corrections. Approved values are revalidated by the backend." />
    {actionError && <p role="alert" className="mb-3 text-sm text-destructive">{toApiError(actionError).message}</p>}
    {query.isPending ? <PageLoader /> : query.isError ? <QueryFailure error={query.error} retry={() => void query.refetch()} /> : query.data.items.length === 0 ? <EmptyState title="No pending suggestions" description="New suggestions appear when validation finds a fixable value." /> : <><TableFrame><thead><tr>{["File", "Field", "Original", "Suggested", "Confidence", "Method", "Review"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{query.data.items.map((item) => <tr key={item.id}><TextCell><Link className="text-primary hover:underline" to={`/monitoring/${item.file_id}`}>{item.file_id}</Link></TextCell><TextCell>{item.field_name}</TextCell><TextCell>{item.original_value ?? "—"}</TextCell><TextCell>{item.suggested_value}</TextCell><TextCell>{Math.round(item.confidence_score * 100)}%</TextCell><TextCell>{item.method}</TextCell><TextCell>{can("corrections:review") ? <div className="flex gap-2"><Button size="sm" disabled={approve.isPending || reject.isPending} onClick={() => approve.mutate(item.id)}>Approve</Button><Button size="sm" variant="outline" disabled={approve.isPending || reject.isPending} onClick={() => reject.mutate(item.id)}>Reject</Button></div> : <span className="text-muted-foreground">Review access required</span>}</TextCell></tr>)}</tbody></TableFrame><Pager page={page} total={query.data.total} pageSize={query.data.page_size} onChange={setPage} /></>}
  </>;
}

function AnomalyTable({ anomalies, onReview }: { anomalies: Anomaly[]; onReview?: (input: { id: string; status: Anomaly["review_status"] }) => void }) {
  if (anomalies.length === 0) return <EmptyState title="No anomalies found" description="Anomaly reports appear here after processing." />;
  return <TableFrame><thead><tr>{["File", "Row", "Type", "Severity", "Score", "Explanation", "Review"].map((label) => <th key={label} className={cellClass}>{label}</th>)}</tr></thead><tbody>{anomalies.map((anomaly) => <tr key={anomaly.id}><TextCell><Link className="text-primary hover:underline" to={`/monitoring/${anomaly.file_id}`}>{anomaly.filename ?? anomaly.file_id}</Link></TextCell><TextCell>{anomaly.row_number ?? "—"}</TextCell><TextCell>{anomaly.anomaly_type}</TextCell><TextCell><SeverityBadge severity={anomaly.severity} /></TextCell><TextCell>{anomaly.anomaly_score.toFixed(3)}</TextCell><TextCell><span>{anomaly.explanation}</span><span className="mt-1 block text-xs text-muted-foreground">{anomaly.recommended_action}</span></TextCell><TextCell>{onReview && anomaly.review_status === "pending" ? <div className="flex flex-wrap gap-1">{(["reviewed", "dismissed", "escalated"] as const).map((status) => <Button key={status} size="sm" variant="outline" onClick={() => onReview({ id: anomaly.id, status })}>{status}</Button>)}</div> : anomaly.review_status}</TextCell></tr>)}</tbody></TableFrame>;
}

export function InsightsPage() {
  const client = useQueryClient();
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const anomalies = useQuery({ queryKey: ["anomalies", page], queryFn: () => bankflowService.anomalies({ page, page_size: 25 }) });
  const models = useQuery({ queryKey: ["models"], queryFn: () => bankflowService.models() });
  const review = useMutation({ mutationFn: ({ id, status }: { id: string; status: Anomaly["review_status"] }) => bankflowService.reviewAnomaly(id, status), onSuccess: () => client.invalidateQueries({ queryKey: ["anomalies"] }) });
  return <><PageHeader title="AI insights" description="Backend anomaly review and reported model availability." />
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