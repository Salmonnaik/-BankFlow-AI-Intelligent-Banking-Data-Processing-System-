import { cn } from "@/lib/utils";
import type { Severity } from "@/types";
import { getFileStatusMeta, SEVERITY_META, TONE_CLASSES } from "@/utils/status";

const BADGE_BASE =
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium";

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  const meta = getFileStatusMeta(status);
  const Icon = meta.icon;
  return (
    <span className={cn(BADGE_BASE, TONE_CLASSES[meta.tone], className)}>
      <Icon className={cn("size-3.5", meta.spin && "motion-safe:animate-spin")} aria-hidden />
      {meta.label}
    </span>
  );
}

export function SeverityBadge({ severity, className }: { severity: Severity; className?: string }) {
  const meta = SEVERITY_META[severity] ?? SEVERITY_META.low;
  return (
    <span className={cn(BADGE_BASE, TONE_CLASSES[meta.tone], severity === "critical" && "font-semibold", className)}>
      {meta.label}
    </span>
  );
}
