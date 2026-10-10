function positiveNumber(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

export const env = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, ""),
  wsUrl: import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws",
  demoMode: import.meta.env.VITE_DEMO_MODE === "true",
  maxFileSizeMb: positiveNumber(import.meta.env.VITE_MAX_FILE_SIZE_MB, 1024),
} as const;

/** Mandatory hackathon rule. Not configurable; the backend enforces it too. */
export const MAX_FILES_PER_BATCH = 5;
