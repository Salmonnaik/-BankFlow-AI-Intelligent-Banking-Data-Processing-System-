import {
  AlertTriangle, CheckCircle2, Clock, Database, HelpCircle,
  Loader2, ScanSearch, ShieldAlert, XCircle, type LucideIcon,
} from "lucide-react";
import type { FileStatus, Severity } from "@/types";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger";

export interface StatusMeta {
  label: string;
  tone: Tone;
  icon: LucideIcon;
  active: boolean;
  spin?: boolean;
}

export const FILE_STATUS_META: Record<FileStatus, StatusMeta> = {
  queued: { label: "Queued", tone: "neutral", icon: Clock, active: true },
  processing: { label: "Processing", tone: "info", icon: Loader2, active: true, spin: true },
  validating: { label: "Validating", tone: "info", icon: ScanSearch, active: true },
  loading: { label: "Loading", tone: "info", icon: Database, active: true },
  completed: { label: "Completed", tone: "success", icon: CheckCircle2, active: false },
  completed_with_warnings: { label: "Completed with warnings", tone: "warning", icon: AlertTriangle, active: false },
  failed: { label: "Failed", tone: "danger", icon: XCircle, active: false },
  quarantined: { label: "Quarantined", tone: "danger", icon: ShieldAlert, active: false },
};

export const UNKNOWN_STATUS_META: StatusMeta = {
  label: "Unknown", tone: "neutral", icon: HelpCircle, active: false,
};

export function getFileStatusMeta(status: string): StatusMeta {
  return FILE_STATUS_META[status as FileStatus] ?? UNKNOWN_STATUS_META;
}

export const ACTIVE_FILE_STATUSES = (Object.keys(FILE_STATUS_META) as FileStatus[]).filter(
  (status) => FILE_STATUS_META[status].active,
);

export const SEVERITY_META: Record<Severity, { label: string; tone: Tone }> = {
  low: { label: "Low", tone: "neutral" },
  medium: { label: "Medium", tone: "warning" },
  high: { label: "High", tone: "danger" },
  critical: { label: "Critical", tone: "danger" },
};

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-muted text-muted-foreground border-border",
  info: "bg-info/10 text-info border-info/30",
  success: "bg-success/10 text-success border-success/30",
  warning: "bg-warning/10 text-warning border-warning/30",
  danger: "bg-destructive/10 text-destructive border-destructive/30",
};

export const TONE_DOT: Record<Tone, string> = {
  neutral: "bg-muted-foreground",
  info: "bg-info",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-destructive",
};
