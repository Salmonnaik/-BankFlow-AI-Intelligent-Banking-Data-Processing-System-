import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { env } from "@/config/env";
import { useRealtimeStatus } from "@/hooks/useRealtime";
import { cn } from "@/lib/utils";
import type { ConnectionStatus } from "@/services/realtime.service";

interface Meta { label: string; dot: string; description: string }

const STATUS_META: Record<ConnectionStatus, Meta> = {
  connected: { label: "Live", dot: "bg-success", description: "Receiving real-time processing updates." },
  connecting: { label: "Connecting", dot: "bg-warning motion-safe:animate-pulse", description: "Opening the live update channel." },
  reconnecting: { label: "Reconnecting", dot: "bg-warning motion-safe:animate-pulse", description: "Live updates paused. Pages refresh on a timer until the connection returns." },
  disconnected: { label: "Offline", dot: "bg-destructive", description: "Live updates unavailable. Pages refresh on a timer instead." },
  idle: { label: "Idle", dot: "bg-muted-foreground", description: "Live updates start after sign-in." },
};

const DEMO_META: Meta = { label: "Demo", dot: "bg-warning", description: "Demo mode has no live connection." };

export function ConnectionStatusIndicator() {
  const status = useRealtimeStatus();
  const meta = env.demoMode ? DEMO_META : STATUS_META[status];

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          aria-label={`Live updates: ${meta.label}. ${meta.description}`}
          className="hidden items-center gap-2 rounded-full border bg-card px-3 py-1 text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:inline-flex"
        >
          <span className={cn("size-2 rounded-full", meta.dot)} aria-hidden />
          {meta.label}
        </span>
      </TooltipTrigger>
      <TooltipContent side="bottom" className="max-w-64">{meta.description}</TooltipContent>
    </Tooltip>
  );
}
