import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthForm } from "./features/auth/AuthForm";
import { useAuth } from "./features/auth/context";
import { ReservationPage } from "./features/reservations/ReservationPage";
import { BrowseCatalogPage } from "./features/resources/BrowseCatalogPage";
import { BrowseDetailPage } from "./features/resources/BrowseDetailPage";
import { BrowseLayout } from "./features/resources/BrowseLayout";

export default function App() {
  const { user } = useAuth();
  return (
    <AppShell>
      <Routes>
        <Route path="/login" element={<AuthForm key="login" />} />
        <Route path="/register" element={<AuthForm key="register" registering />} />
        <Route path="/resources" element={<BrowseLayout />}>
          <Route index element={<BrowseCatalogPage />} />
          <Route path=":resourceId" element={<BrowseDetailPage />} />
        </Route>
        <Route path="/reserve" element={<ReservationPage />} />
        <Route path="*" element={<Navigate to={user ? "/resources" : "/login"} replace />} />
      </Routes>
    </AppShell>
  );
}
