import { Loader2 } from "lucide-react";

export function FullPageLoader({ label = "Loading BankFlow AI…" }: { label?: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background" role="status" aria-live="polite">
      <div className="flex flex-col items-center gap-3">
        <Loader2 className="size-8 text-primary motion-safe:animate-spin" aria-hidden />
        <p className="text-sm text-muted-foreground">{label}</p>
      </div>
    </div>
  );
}

export function PageLoader({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center py-24" role="status" aria-live="polite">
      <Loader2 className="mr-2 size-5 text-primary motion-safe:animate-spin" aria-hidden />
      <span className="text-sm text-muted-foreground">{label}</span>
    </div>
  );
}
