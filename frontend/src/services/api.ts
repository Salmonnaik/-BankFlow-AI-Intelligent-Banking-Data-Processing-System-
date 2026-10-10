import axios, { type AxiosInstance } from "axios";
import { env } from "@/config/env";
import type { ApiErrorBody } from "@/types";

const TOKEN_KEY = "bankflow.access_token";
export const UNAUTHORIZED_EVENT = "bankflow:unauthorized";

/** sessionStorage: the token is cleared when the tab closes. Prefer httpOnly cookies in production. */
export const tokenStorage = {
  get(): string | null {
    try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
  },
  set(token: string): void {
    try { sessionStorage.setItem(TOKEN_KEY, token); } catch { /* storage unavailable */ }
  },
  clear(): void {
    try { sessionStorage.removeItem(TOKEN_KEY); } catch { /* storage unavailable */ }
  },
};

export class ApiError extends Error {
  readonly status: number | null;
  readonly code: string;
  readonly details: unknown;

  constructor(message: string, status: number | null, code: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function defaultMessage(status: number): string {
  switch (status) {
    case 400: return "The request was invalid.";
    case 401: return "Your session has expired. Sign in again.";
    case 403: return "Your role does not allow this action.";
    case 404: return "The requested item was not found.";
    case 409: return "This action conflicts with the item's current state. Refresh and try again.";
    case 413: return "The upload is larger than the server allows.";
    case 422: return "Some submitted values are invalid.";
    case 429: return "Too many requests. Wait a moment and try again.";
    default: return status >= 500 ? "The server hit an error. Try again shortly." : `Request failed (${status}).`;
  }
}

function extractMessage(body: ApiErrorBody | undefined): string | null {
  if (!body) return null;
  if (body.error?.message) return body.error.message;
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail) && body.detail.length > 0) {
    return body.detail.map((item) => item.msg).join("; ");
  }
  return null;
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    if (!error.response) {
      const timedOut = error.code === "ECONNABORTED";
      return new ApiError(
        timedOut ? "The server took too long to respond." : "Cannot reach the BankFlow API. Check that the backend is running.",
        null,
        timedOut ? "TIMEOUT" : "NETWORK_ERROR",
      );
    }
    const { status, data } = error.response;
    return new ApiError(
      extractMessage(data) ?? defaultMessage(status),
      status,
      data?.error?.code ?? `HTTP_${status}`,
      data?.error?.details ?? data?.detail,
    );
  }
  if (error instanceof Error) return new ApiError(error.message, null, "UNKNOWN");
  return new ApiError("An unexpected error occurred.", null, "UNKNOWN");
}

export const api: AxiosInstance = axios.create({
  baseURL: `${env.apiBaseUrl}/api`,
  timeout: 30_000,
  headers: { Accept: "application/json" },
});

api.interceptors.request.use((config) => {
  const token = tokenStorage.get();
  if (token) config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      !error.config?.url?.includes("/auth/login")
    ) {
      tokenStorage.clear();
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    return Promise.reject(toApiError(error));
  },
);
