import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { useAuth } from "../context/AuthProvider";
import type { Role } from "../types/contracts";

interface RequireAuthProps {
  children: ReactNode;
  /** If set, only this role may render `children`; anyone else is bounced to their own landing route. */
  role?: Role;
}

function landingRouteFor(role: Role): string {
  return role === "pilot" ? "/" : "/observer";
}

/**
 * Replaces the old manual Command/Observer nav toggle: where you land (and
 * what you can reach) is now decided by your logged-in role, not a link you
 * happen to click.
 */
export function RequireAuth({ children, role }: RequireAuthProps) {
  const { token, role: currentRole } = useAuth();

  if (!token || !currentRole) {
    return <Navigate to="/login" replace />;
  }
  if (role && currentRole !== role) {
    return <Navigate to={landingRouteFor(currentRole)} replace />;
  }
  return <>{children}</>;
}
