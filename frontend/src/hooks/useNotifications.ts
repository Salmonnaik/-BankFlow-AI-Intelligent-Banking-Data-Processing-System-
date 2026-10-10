import { useSyncExternalStore } from "react";
import { notificationStore, type AppNotification } from "@/services/notification.store";

export function useNotifications(): AppNotification[] {
  return useSyncExternalStore(notificationStore.subscribe, notificationStore.getSnapshot);
}
