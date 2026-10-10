
import type { ReactNode } from "react";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { ShieldX } from "lucide-react";

import { EmptyState } from "@/components/common/EmptyState";
import { FullPageLoader } from "@/components/common/Loaders";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/useAuth";
import type { Permission } from "@/utils/permissions";

interface ProtectedRouteProps {
  permission?: Permission;
  children?: ReactNode;
}

export function ProtectedRoute({
  permission,
  children,
}: ProtectedRouteProps) {
  const { status, can } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <FullPageLoader label="Restoring your session…" />;
  }

  if (status === "unauthenticated") {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: location }}
      />
    );
  }

  if (permission && !can(permission)) {
    return (
      <EmptyState
        icon={ShieldX}
        title="Your role can't open this module"
        description="Ask an administrator to change your role if you need access."
        action={
          <Button asChild variant="outline">
            <Link to="/">Go to home</Link>
          </Button>
        }
      />
    );
  }

  return children ? <>{children}</> : <Outlet />;
}

export function PublicOnlyRoute({
  children,
}: {
  children: ReactNode;
}) {
  const { status } = useAuth();

  if (status === "loading") {
    return <FullPageLoader label="Restoring your session…" />;
  }

  if (status === "authenticated") {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}
