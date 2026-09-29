import { Link, Navigate, Route, Routes } from "react-router-dom";
import { AuthForm } from "./features/auth/AuthForm";
import { useAuth } from "./features/auth/context";

function Resources() {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  return <section aria-labelledby="catalog-title"><h1 id="catalog-title">Catalog</h1>
    <p className="page-purpose">Access shared campus rooms and equipment.</p>
    <section className="welcome-card"><h2>Welcome, {user.name}.</h2><p>You’re signed in and ready to get started.</p>
    <dl><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Account</dt><dd>{user.role === "administrator" ? "Administrator" : "Student"}</dd></div></dl>
    <p className="muted">Campus resources will appear here as the catalog becomes available.</p></section></section>;
}
export default function App() {
  const { user, signOut } = useAuth();
  return <><a className="skip-link" href="#main-content">Skip to main content</a>
    <header className="site-header"><div className="header-inner"><Link className="brand" to="/resources">Allocat</Link>
    {user && <nav className="account-nav" aria-label="Account">{user.role === "administrator" && <span className="admin-tag">Admin</span>}
      <button type="button" className="nav-button" onClick={signOut}>Sign out</button></nav>}
  </div></header><main id="main-content" tabIndex={-1}><Routes>
    <Route path="/login" element={<AuthForm key="login" />} />
    <Route path="/register" element={<AuthForm key="register" registering />} />
    <Route path="/resources" element={<Resources />} />
    <Route path="*" element={<Navigate to={user ? "/resources" : "/login"} replace />} />
  </Routes></main><footer className="site-footer">Allocat, a CS 3398 project at Texas State University</footer></>;
}
