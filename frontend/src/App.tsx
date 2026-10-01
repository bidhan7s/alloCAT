import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthForm } from "./features/auth/AuthForm";
import { useAuth } from "./features/auth/context";
import { ReservationPage } from "./features/reservations/ReservationPage";
import { ResourceCatalog } from "./features/resources/ResourceCatalog";

function Resources() {
  const { user, request } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  return <ResourceCatalog request={request} />;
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
