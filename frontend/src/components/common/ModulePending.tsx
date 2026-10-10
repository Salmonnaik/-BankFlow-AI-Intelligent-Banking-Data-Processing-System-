import { Construction } from "lucide-react";
import { EmptyState } from "./EmptyState";

interface ModulePendingProps {
  title: string;
  phase: number;
  description: string;
}

/** Temporary placeholder; each route swaps to its real page in a later phase. */
export function ModulePending({ title, phase, description }: ModulePendingProps) {
  return (
    <EmptyState
      icon={Construction}
      title={`${title} is built in Phase ${phase}`}
      description={description}
    />
  );
}
