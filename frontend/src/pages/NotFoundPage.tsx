import { Link } from "react-router-dom";
import { SearchX } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";

export default function NotFoundPage() {
  return (
    <EmptyState
      icon={SearchX}
      title="This page doesn't exist"
      description="Check the address, or use the sidebar to open a module."
      action={<Button asChild variant="outline"><Link to="/">Go to overview</Link></Button>}
    />
  );
}
