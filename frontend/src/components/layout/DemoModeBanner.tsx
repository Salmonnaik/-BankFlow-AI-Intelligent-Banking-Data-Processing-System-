import { FlaskConical } from "lucide-react";
import { env } from "@/config/env";

export function DemoModeBanner() {
  if (!env.demoMode) return null;
  return (
    <div role="status" className="flex items-center gap-2 border-b border-warning/30 bg-warning/10 px-4 py-2 text-xs font-medium text-foreground md:px-6">
      <FlaskConical className="size-4 shrink-0 text-warning" aria-hidden />
      Demo mode: every figure on screen is synthetic and does not come from a live banking backend.
    </div>
  );
}
