# BankFlow AI — Frontend

**Process Faster. Monitor Smarter. Bank with Confidence.**

React frontend for BankFlow AI, a platform for concurrent banking file processing and monitoring with AI-driven insights.

> **Status: Phase 1 of 6.** This release covers project setup, the design system, routing, authentication, role-aware navigation, and the app shell (sidebar, top bar, connection status, notifications, theme toggle). The module pages show labelled placeholders until their phase lands.

## Tech stack

| Layer | Tools |
|---|---|
| Framework | React 19, TypeScript 5.9 (strict), Vite 7 |
| Styling | Tailwind CSS 4, shadcn/ui (Radix), Lucide icons, IBM Plex Sans |
| Data | TanStack Query 5, Axios |
| Routing | React Router 7 |
| Charts | Recharts 3 (used from Phase 5) |
| Real-time | Native WebSocket client with reconnection and backoff |

## Quick start

Requires Node.js 20 or newer.

```bash
npm install
npm run dev
```

Open http://localhost:5173.

The included `.env` starts in **demo mode**, so no backend is needed. Sign in with any password using one of these accounts:

| Email | Role | Can see |
|---|---|---|
| admin@bankflow.demo | Administrator | Everything |
| operator@bankflow.demo | Operator | Everything except system settings management |
| viewer@bankflow.demo | Viewer | Read-only; no Upload or Audit Logs |

To connect to the real FastAPI backend, set `VITE_DEMO_MODE=false` in `.env` and restart `npm run dev`.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Start the dev server with hot reload |
| `npm run typecheck` | Run the TypeScript compiler without emitting files |
| `npm run build` | Type-check and build for production into `dist/` |
| `npm run preview` | Serve the production build locally |

These work the same in Windows PowerShell, Command Prompt, macOS and Linux.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | FastAPI origin. The client calls `${VITE_API_BASE_URL}/api/...` |
| `VITE_WS_URL` | `ws://localhost:8000/ws` | WebSocket endpoint. The token is sent as `?token=` |
| `VITE_DEMO_MODE` | `false` in `.env.example` | `true` uses synthetic demo data and shows a demo banner |
| `VITE_MAX_FILE_SIZE_MB` | `50` | Client-side size check only. The backend enforces the real limit |

To recreate `.env`: `copy .env.example .env` on Windows, or `cp .env.example .env` on macOS/Linux.

Never put database credentials or API secrets in frontend environment variables; everything prefixed `VITE_` is visible in the browser.

## Project structure

```
src/
  components/
    ui/            shadcn/ui primitives (generated style; edit sparingly)
    common/        StatusBadge, EmptyState, ErrorState, Loaders, PageHeader
    layout/        Sidebar, TopBar, connection status, notifications, user menu
    dashboard/ upload/ monitoring/ validation/ anomalies/ resolution/ analytics/
                   feature components (filled in Phases 2–6)
  config/          env.ts (typed env), navigation.ts (sidebar + role gating)
  demo/            synthetic demo adapters, kept apart from real services
  hooks/           useAuth, useRealtime, useNotifications
  layouts/         AppLayout (sidebar + top bar + routed page)
  lib/             cn() class helper
  pages/           route-level pages
  providers/       AuthProvider and context
  routes/          AppRoutes, ProtectedRoute
  services/        api.ts (Axios + error handling), auth, realtime, query client
  types/           shared TypeScript interfaces matching backend JSON
  utils/           formatting, status metadata, permissions
```

## Backend contract (agree these with the backend developer)

**Authentication**
- `POST /api/auth/login` with JSON `{ "email", "password" }` returns `{ "access_token", "token_type", "user": { "id", "name", "email", "role" } }`. `role` is one of `administrator`, `operator`, `viewer`.
- `GET /api/auth/me` with `Authorization: Bearer <token>` returns the user object.
- A 401 response from any endpoint signs the user out.

**Errors.** Either FastAPI's default `{ "detail": ... }` or `{ "error": { "code", "message", "details" } }`. Both are displayed correctly.

**Pagination.** `{ "items": [...], "total", "page", "page_size" }`.

**Field conventions.** JSON fields are snake_case. IDs are strings, so PostgreSQL UUIDs and MongoDB ObjectIds both work. Money amounts must be serialized as decimal strings, not floats.

**WebSocket messages.** `{ "type": "<event>", "payload": {...}, "timestamp": "<ISO 8601>" }`. Event types and payloads are defined in `RealtimeEventMap` in `src/types/index.ts`. Close the socket with code `4401` to reject an invalid token; the client will not retry.

The full set of entity interfaces (`Batch`, `BankFile`, `ProcessingJob`, `Transaction`, `ValidationError`, `Anomaly`, `CorrectionSuggestion`, `ProcessingPrediction`, `ModelStatus`, `DashboardSummary`) is in `src/types/index.ts`. `BankFile` is used instead of `File` to avoid clashing with the browser's built-in `File` type.

## Security notes

- Role checks in the UI only hide or disable controls. The backend must authorize every request.
- The access token is kept in `sessionStorage` and cleared when the tab closes. For production, prefer httpOnly cookies.
- Demo mode never calls the backend and is labelled on every screen.

## Roadmap

| Phase | Scope |
|---|---|
| 1 ✅ | Setup, design system, routing, auth, app shell |
| 2 | Batch/file/analytics services and the five-file batch upload page |
| 3 | File monitoring table, file details, live updates and polling fallback |
| 4 | Validation reports and Resolution Centre |
| 5 | Overview dashboard, AI insights and processing analytics |
| 6 | Audit logs, settings, demo data adapter, tests and final docs |

## Troubleshooting

- **"Cannot reach the BankFlow API"**: the backend isn't running at `VITE_API_BASE_URL`, or CORS isn't allowing `http://localhost:5173`. Add that origin to FastAPI's `CORSMiddleware`.
- **Connection pill shows "Reconnecting" or "Offline"**: the WebSocket endpoint isn't reachable. The app keeps working; live updates resume when it connects.
- **Changes to `.env` have no effect**: restart `npm run dev`. Vite reads env files only at startup.
- **`@/` imports not resolving in your editor**: open the `frontend` folder itself as the workspace root so the editor picks up `tsconfig.json`.
