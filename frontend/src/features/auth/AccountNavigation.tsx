import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "./context";
import type { User } from "./types";

export interface NavigationItem {
  to: string;
  label: string;
  roles?: readonly User["role"][];
}

// Feature owners can place this inside their shell without duplicating auth.
export function AccountNavigation({ items }: { items: readonly NavigationItem[] }) {
  const { user, status, signOut } = useAuth();
  const { pathname } = useLocation();
  if (status !== "authenticated" || !user || pathname === "/login" || pathname === "/register") return null;
  return <nav className="account-nav" aria-label="Account">
    {items.filter(item => !item.roles || item.roles.includes(user.role)).map(item =>
      <NavLink key={item.to} to={item.to} className="account-link">{item.label}</NavLink>)}
    {user.role === "administrator" && <span className="admin-tag">Admin</span>}
    <button type="button" className="nav-button" onClick={signOut}>Sign out</button>
  </nav>;
}
