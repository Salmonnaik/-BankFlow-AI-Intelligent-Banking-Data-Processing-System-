import { useEffect, useSyncExternalStore } from "react";
import { env } from "@/config/env";
import { realtimeService, type ConnectionStatus } from "@/services/realtime.service";
import { useAuth } from "./useAuth";

export function useRealtimeStatus(): ConnectionStatus {
  return useSyncExternalStore(realtimeService.onStatus, realtimeService.getStatus, realtimeService.getStatus);
}

/** Opens the socket while signed in; closes it on sign-out or unmount. */
export function useRealtimeConnection(): void {
  const { token, status } = useAuth();
  useEffect(() => {
    if (status !== "authenticated" || !token || env.demoMode) return;
    realtimeService.connect(token);
    return () => realtimeService.disconnect();
  }, [token, status]);
}
