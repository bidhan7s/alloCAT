import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "./context";
import type { User } from "./types";

/** UI access checks only; protected APIs must still enforce authorization. */
export function RequireAccess({ roles = ["student", "administrator"] }: { roles?: readonly User["role"][] }) {
  const { user, status } = useAuth();
  const location = useLocation();
  const returnTo = location.pathname + location.search + location.hash;

  // The login page owns account-lookup progress and retry. Never mount private
  // children until /me has supplied an authenticated identity.
  if (status !== "authenticated" || !user) {
    return <Navigate to="/login" replace state={{ returnTo }} />;
  }
  if (!roles.includes(user.role)) {
    return <Navigate to="/forbidden" replace />;
  }
  return <Outlet />;
}
