import { env } from "@/config/env";
import { UNAUTHORIZED_EVENT } from "@/services/api";
import type { RealtimeEventMap, RealtimeEventType, RealtimeMessage } from "@/types";

export type ConnectionStatus = "idle" | "connecting" | "connected" | "reconnecting" | "disconnected";

type Handler<T extends RealtimeEventType> = (payload: RealtimeEventMap[T], message: RealtimeMessage<T>) => void;
type AnyHandler = (payload: unknown, message: RealtimeMessage) => void;

const BASE_BACKOFF_MS = 1_000;
const MAX_BACKOFF_MS = 30_000;
/** Close codes meaning "don't retry": policy violation or the backend's auth-rejected code. */
const NO_RETRY_CODES = new Set([1008, 4401, 4403]);

class RealtimeService {
  private socket: WebSocket | null = null;
  private status: ConnectionStatus = "idle";
  private token: string | null = null;
  private attempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private shouldReconnect = false;
  private readonly statusListeners = new Set<(status: ConnectionStatus) => void>();
  private readonly handlers = new Map<RealtimeEventType, Set<AnyHandler>>();
  private readonly anyHandlers = new Set<AnyHandler>();

  connect(token: string): void {
    this.token = token;
    this.shouldReconnect = true;
    const state = this.socket?.readyState;
    if (state === WebSocket.OPEN || state === WebSocket.CONNECTING) return;
    this.open();
  }

  disconnect(): void {
    this.shouldReconnect = false;
    this.clearTimer();
    this.attempt = 0;
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close(1000, "client disconnect");
      this.socket = null;
    }
    this.setStatus("disconnected");
  }

  on<T extends RealtimeEventType>(type: T, handler: Handler<T>): () => void {
    const set = this.handlers.get(type) ?? new Set<AnyHandler>();
    set.add(handler as unknown as AnyHandler);
    this.handlers.set(type, set);
    return () => {
      set.delete(handler as unknown as AnyHandler);
    };
  }

  onAny(handler: AnyHandler): () => void {
    this.anyHandlers.add(handler);
    return () => {
      this.anyHandlers.delete(handler);
    };
  }

  onStatus = (listener: (status: ConnectionStatus) => void): (() => void) => {
    this.statusListeners.add(listener);
    return () => {
      this.statusListeners.delete(listener);
    };
  };

  getStatus = (): ConnectionStatus => this.status;

  private open(): void {
    if (!this.token) return;
    this.setStatus(this.attempt === 0 ? "connecting" : "reconnecting");

    let socket: WebSocket;
    try {
      const url = new URL(env.wsUrl);
      url.searchParams.set("token", this.token);
      socket = new WebSocket(url.toString());
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.socket = socket;

    socket.onopen = () => {
      this.attempt = 0;
      this.setStatus("connected");
    };
    socket.onmessage = (event: MessageEvent) => this.dispatch(event.data);
    socket.onerror = () => {
      /* onclose always follows and handles reconnection */
    };
    socket.onclose = (event: CloseEvent) => {
      this.socket = null;
      if (NO_RETRY_CODES.has(event.code)) {
        this.shouldReconnect = false;
        this.setStatus("disconnected");
        if (event.code === 4401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
        return;
      }
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (!this.shouldReconnect) {
      this.setStatus("disconnected");
      return;
    }
    this.clearTimer();
    // Exponential backoff with jitter so many tabs don't reconnect in lockstep
    const delay = Math.min(MAX_BACKOFF_MS, BASE_BACKOFF_MS * 2 ** this.attempt) * (0.5 + Math.random() * 0.5);
    this.attempt += 1;
    this.setStatus("reconnecting");
    this.reconnectTimer = setTimeout(() => this.open(), delay);
  }

  private dispatch(raw: unknown): void {
    if (typeof raw !== "string") return;
    let message: RealtimeMessage;
    try {
      message = JSON.parse(raw) as RealtimeMessage;
    } catch {
      return;
    }
    if (!message || typeof message.type !== "string") return;
    this.handlers.get(message.type)?.forEach((handler) => handler(message.payload, message));
    this.anyHandlers.forEach((handler) => handler(message.payload, message));
  }

  private setStatus(next: ConnectionStatus): void {
    if (this.status === next) return;
    this.status = next;
    this.statusListeners.forEach((listener) => listener(next));
  }

  private clearTimer(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }
}

export const realtimeService = new RealtimeService();
