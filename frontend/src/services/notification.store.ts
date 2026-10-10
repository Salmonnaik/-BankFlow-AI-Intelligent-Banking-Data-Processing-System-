import type { Tone } from "@/utils/status";

export interface AppNotification {
  id: string;
  title: string;
  description?: string;
  tone: Tone;
  href?: string;
  createdAt: string;
  read: boolean;
}

const MAX_NOTIFICATIONS = 50;
let notifications: AppNotification[] = [];
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((listener) => listener());

export const notificationStore = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  getSnapshot(): AppNotification[] {
    return notifications;
  },
  push(input: Omit<AppNotification, "id" | "createdAt" | "read">): void {
    const item: AppNotification = {
      ...input,
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
      read: false,
    };
    notifications = [item, ...notifications].slice(0, MAX_NOTIFICATIONS);
    emit();
  },
  markAllRead(): void {
    notifications = notifications.map((n) => (n.read ? n : { ...n, read: true }));
    emit();
  },
  clear(): void {
    notifications = [];
    emit();
  },
};
