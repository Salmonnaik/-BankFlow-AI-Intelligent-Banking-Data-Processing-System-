import {
  Activity, BarChart3, BrainCircuit, FileWarning, LayoutDashboard,
  ScrollText, Settings, Upload, Wrench, type LucideIcon,
} from "lucide-react";
import type { Permission } from "@/utils/permissions";

export interface NavItem {
  path: string;
  label: string;
  description: string;
  icon: LucideIcon;
  permission?: Permission;
}

export const NAV_ITEMS: NavItem[] = [
  { path: "/overview", label: "Overview", icon: LayoutDashboard, description: "Processing health across all batches" },
  { path: "/upload", label: "Upload Files", icon: Upload, description: "Submit up to 5 banking files per batch", permission: "files:upload" },
  { path: "/monitoring", label: "File Monitoring", icon: Activity, description: "Live status of every file and job" },
  { path: "/validation", label: "Validation Reports", icon: FileWarning, description: "File-level errors and rejected records" },
  { path: "/insights", label: "AI Insights", icon: BrainCircuit, description: "Anomalies, predictions and model status" },
  { path: "/resolution", label: "Resolution Centre", icon: Wrench, description: "Review and approve record corrections" },
  { path: "/analytics", label: "Processing Analytics", icon: BarChart3, description: "Throughput, durations and benchmarks" },
  { path: "/audit", label: "Audit Logs", icon: ScrollText, description: "Who changed what, and why", permission: "audit:view" },
  { path: "/settings", label: "Settings", icon: Settings, description: "Preferences and system configuration" },
];

export function findNavItem(pathname: string): NavItem | undefined {
  if (pathname === "/overview") return NAV_ITEMS[0];
  return NAV_ITEMS.find(
    (item) => item.path !== "/" && (pathname === item.path || pathname.startsWith(`${item.path}/`)),
  );
}
