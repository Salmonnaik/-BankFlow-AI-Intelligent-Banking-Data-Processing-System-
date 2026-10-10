import { Suspense, useEffect, useState } from "react";
import { Outlet } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { PageLoader } from "@/components/common/Loaders";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { DemoModeBanner } from "@/components/layout/DemoModeBanner";
import { TopBar } from "@/components/layout/TopBar";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { useRealtimeConnection } from "@/hooks/useRealtime";
import { realtimeService } from "@/services/realtime.service";

export function AppLayout() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const queryClient = useQueryClient();
  useRealtimeConnection();

  useEffect(() => realtimeService.onAny((_payload, message) => {
    const payload = message.payload as { file_id?: string; batch_id?: string };
    if (message.type.startsWith("file.") || message.type === "batch.registered") {
      void queryClient.invalidateQueries({ queryKey: ["files"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["batches"] });
      if (payload.batch_id) void queryClient.invalidateQueries({ queryKey: ["batch", payload.batch_id] });
      if (payload.file_id) void queryClient.invalidateQueries({ queryKey: ["file", payload.file_id] });
    }
    if (message.type.startsWith("correction.")) void queryClient.invalidateQueries({ queryKey: ["corrections"] });
    if (message.type.startsWith("anomaly.") || message.type === "file.anomaly_detected") void queryClient.invalidateQueries({ queryKey: ["anomalies"] });
  }), [queryClient]);

  return (
    <div className="min-h-screen bg-background">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
      >
        Skip to main content
      </a>

      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 lg:block">
        <AppSidebar />
      </aside>

      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent side="left" className="w-72 border-none p-0 [&>button]:text-sidebar-foreground">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">BankFlow AI modules</SheetDescription>
          <AppSidebar onNavigate={() => setMobileNavOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="flex min-h-screen flex-col lg:pl-64">
        <DemoModeBanner />
        <TopBar onOpenMobileNav={() => setMobileNavOpen(true)} />
        <main id="main-content" tabIndex={-1} className="flex-1 px-4 py-6 focus:outline-none md:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1600px]">
            <Suspense fallback={<PageLoader />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
    </div>
  );
}
