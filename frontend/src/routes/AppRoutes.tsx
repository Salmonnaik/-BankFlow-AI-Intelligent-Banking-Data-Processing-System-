
import { lazy, Suspense } from "react";
import { Route, Routes, useParams } from "react-router-dom";

import LandingPage from "../pages/LandingPage";
import { FullPageLoader } from "@/components/common/Loaders";
import { AppLayout } from "@/layouts/AppLayout";
import { ProtectedRoute, PublicOnlyRoute } from "./ProtectedRoute";

const LoginPage = lazy(() => import("@/pages/LoginPage"));
const NotFoundPage = lazy(() => import("@/pages/NotFoundPage"));
const OverviewPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.OverviewPage })));
const UploadPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.UploadPage })));
const MonitoringPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.MonitoringPage })));
const FileDetailsPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.FileDetailsPage })));
const ValidationPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.ValidationPage })));
const ResolutionPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.ResolutionPage })));
const InsightsPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.InsightsPage })));
const AnalyticsPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.AnalyticsPage })));
const AuditPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.AuditPage })));
const SettingsPage = lazy(() => import("@/pages/BankFlowPages").then((module) => ({ default: module.SettingsPage })));

function ResolutionRoute() {
  const { fileId = "", errorId = "" } = useParams();
  return <ResolutionPage key={`${fileId}:${errorId}`} />;
}

export function AppRoutes() {
  return (
    <Suspense fallback={<FullPageLoader />}>
      <Routes>
        {/* Public landing page */}
        <Route path="/" element={<LandingPage />} />

        {/* Login */}
        <Route
          path="/login"
          element={
            <PublicOnlyRoute>
              <LoginPage />
            </PublicOnlyRoute>
          }
        />

        {/* Protected dashboard */}
        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="overview" element={<OverviewPage />} />

            <Route
              path="upload"
              element={
                <ProtectedRoute permission="files:upload">
                  <UploadPage />
                </ProtectedRoute>
              }
            />

            <Route
              path="monitoring"
              element={
                <MonitoringPage />
              }
            />

            <Route
              path="monitoring/:fileId"
              element={
                <FileDetailsPage />
              }
            />

            <Route
              path="validation"
              element={
                <ValidationPage />
              }
            />

            <Route
              path="resolution"
              element={
                <ResolutionPage />
              }
            />

            <Route
              path="resolution/:fileId/:errorId?"
              element={
                <ResolutionRoute />
              }
            />

            <Route
              path="insights"
              element={
                <InsightsPage />
              }
            />

            <Route
              path="analytics"
              element={
                <AnalyticsPage />
              }
            />

            <Route
              path="audit"
              element={
                <ProtectedRoute permission="audit:view">
                  <AuditPage />
                </ProtectedRoute>
              }
            />

            <Route
              path="settings"
              element={
                <SettingsPage />
              }
            />

            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
