import { useId } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "./context";
import type { User } from "./types";
import { useNotificationStatus } from "../notifications/statusContext";

export interface NavigationItem {
  to: string;
  label: string;
  roles?: readonly User["role"][];
}

function NotificationNavigationLink({ label }: { label: string }) {
  const { hasUnread } = useNotificationStatus();
  const descriptionId = useId();
  const description = hasUnread === true ? "Unread notifications"
    : hasUnread === false ? "No unread notifications" : "Unread status unavailable";

  return <span className="inline-flex items-center gap-1">
    <NavLink to="/notifications" className="account-link" aria-describedby={descriptionId}>
      {label}
      {hasUnread === true && <span aria-hidden="true" title={description} className="ml-2 inline-block h-2.5 w-2.5 rounded-full bg-accent-bright" />}
      {hasUnread === null && <span aria-hidden="true" title={description} className="ml-2 text-sm">?</span>}
    </NavLink>
    <span id={descriptionId} className="sr-only" aria-live="polite">{description}</span>
  </span>;
}

// Feature owners can place this inside their shell without duplicating auth.
export function AccountNavigation({ items }: { items: readonly NavigationItem[] }) {
  const { user, status, signOut } = useAuth();
  const { pathname } = useLocation();
  if (status !== "authenticated" || !user || pathname === "/login" || pathname === "/register") return null;
  return <nav className="account-nav" aria-label="Account">
    {items.filter(item => !item.roles || item.roles.includes(user.role)).map(item =>
      item.to === "/notifications" ? <NotificationNavigationLink key={item.to} label={item.label} />
        : <NavLink key={item.to} to={item.to} className="account-link">{item.label}</NavLink>)}
    {user.role === "administrator" && <span className="admin-tag">Admin</span>}
    <button type="button" className="nav-button" onClick={signOut}>Sign out</button>
  </nav>;
}
