import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthForm } from "./features/auth/AuthForm";
import { useAuth } from "./features/auth/context";
import { ReservationPage } from "./features/reservations/ReservationPage";

// Placeholder catalog until SCRUM-58 supplies the real page.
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
  const { user } = useAuth();
  return (
    <AppShell>
      <Routes>
        <Route path="/login" element={<AuthForm key="login" />} />
        <Route path="/register" element={<AuthForm key="register" registering />} />
        <Route path="/resources" element={<Resources />} />
        <Route path="/reserve" element={<ReservationPage />} />
        <Route path="*" element={<Navigate to={user ? "/resources" : "/login"} replace />} />
      </Routes>
    </AppShell>
  );
}
